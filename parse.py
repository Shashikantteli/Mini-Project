"""
PDF Parser Module
Detects all pages in PDF, merges them into a single page, and parses transactions.
Links to output for recent transactions, monthly trends, recurring payments, and other analysis.
"""

import re
import pandas as pd
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional
import pdfplumber
from pypdf import PdfReader
import os


def detect_pdf_pages(pdf_path: str) -> int:
    """
    Detect the total number of pages in a PDF file.
    
    Args:
        pdf_path: Path to the PDF file
        
    Returns:
        Number of pages in the PDF
    """
    try:
        reader = PdfReader(pdf_path)
        num_pages = len(reader.pages)
        print(f"Detected {num_pages} pages in PDF: {pdf_path}")
        return num_pages
    except Exception as e:
        print(f"Error detecting pages: {e}")
        return 0


def merge_pdf_pages(pdf_path: str) -> str:
    """
    Merge all pages of a PDF into a single text content.
    This function extracts text from all pages and combines them.
    
    Args:
        pdf_path: Path to the PDF file
        
    Returns:
        Combined text content from all pages
    """
    merged_text = []
    num_pages = detect_pdf_pages(pdf_path)
    
    if num_pages == 0:
        return ""
    
    try:
        with pdfplumber.open(pdf_path) as pdf:
            print(f"Merging {len(pdf.pages)} pages...")
            for page_num, page in enumerate(pdf.pages, 1):
                try:
                    text = page.extract_text()
                    if text:
                        merged_text.append(f"\n--- Page {page_num} ---\n")
                        merged_text.append(text)
                        print(f"Extracted text from page {page_num}")
                except Exception as e:
                    print(f"Error extracting text from page {page_num}: {e}")
                    continue
        
        combined_text = "\n".join(merged_text)
        print(f"Successfully merged {num_pages} pages into single content")
        return combined_text
    except Exception as e:
        print(f"Error merging PDF pages: {e}")
        return ""


def parse_transaction_line(line: str) -> Optional[Dict]:
    """
    Parse a single line of text to extract transaction information.
    Handles various date formats and transaction patterns.
    FIXED: Excludes years (2000-2099) from being treated as amounts.
    
    Args:
        line: A line of text that may contain transaction data
        
    Returns:
        Dictionary with transaction data or None if not a valid transaction
    """
    if not line or len(line.strip()) < 15:
        return None
    
    # Common date patterns: DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, DD.MM.YYYY
    date_patterns = [
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{4})',    # DD/MM/YYYY or DD-MM-YYYY (4-digit year)
        r'(\d{4}[/-]\d{1,2}[/-]\d{1,2})',    # YYYY-MM-DD or YYYY/MM/DD
        r'(\d{1,2}\.\d{1,2}\.\d{4})',        # DD.MM.YYYY (4-digit year)
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2})',    # DD/MM/YY or DD-MM-YY (2-digit year)
    ]
    
    # Try to find date - be strict to avoid false matches
    date_match = None
    date_str = None
    for pattern in date_patterns:
        date_match = re.search(pattern, line)
        if date_match:
            date_str = date_match.group(1)
            # Validate that it looks like a real date
            start_pos = date_match.start()
            end_pos = date_match.end()
            before = line[max(0, start_pos-1):start_pos] if start_pos > 0 else ' '
            after = line[end_pos:min(len(line), end_pos+1)] if end_pos < len(line) else ' '
            # Date should be separated by space, slash, dash, or start/end of line
            if (before.isdigit() or after.isdigit()) and not (before in [' ', '/', '-', '\t'] or after in [' ', '/', '-', '\t']):
                date_match = None
                date_str = None
                continue
            break
    
    if not date_str:
        return None
    
    # Parse date FIRST to validate it's a real date
    today = date.today()
    current_year = today.year
    max_future_date = today + timedelta(days=90)
    
    date_obj = None
    # Try parsing with different formats (prefer 4-digit years)
    for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d', '%Y/%m/%d', '%d.%m.%Y']:
        try:
            parsed_date = datetime.strptime(date_str, fmt).date()
            if parsed_date <= max_future_date and parsed_date.year >= 2000:
                date_obj = parsed_date
                break
        except:
            continue
    
    # If 4-digit year parsing failed, try 2-digit year
    if not date_obj:
        for fmt in ['%d/%m/%y', '%d-%m-%y']:
            try:
                parsed_date_current = datetime.strptime(date_str, fmt).date()
                parsed_date_previous = None
                
                if parsed_date_current.year > current_year:
                    try:
                        parsed_date_previous = parsed_date_current.replace(year=parsed_date_current.year - 100)
                    except:
                        pass
                
                candidates = []
                if parsed_date_previous and parsed_date_previous.year >= 2000 and parsed_date_previous <= max_future_date:
                    candidates.append(parsed_date_previous)
                if parsed_date_current.year >= 2000 and parsed_date_current <= max_future_date:
                    candidates.append(parsed_date_current)
                
                if candidates:
                    non_future = [d for d in candidates if d <= today]
                    if non_future:
                        date_obj = max(non_future, key=lambda d: (d.year, d.month, d.day))
                    else:
                        date_obj = max(candidates, key=lambda d: (d.year, d.month, d.day))
                    break
            except:
                continue
    
    if not date_obj:
        return None
    
    # Now find amount - CRITICAL: EXCLUDE years (2000-2099)
    amount_str = None
    amount_candidates = []
    
    # Priority 1: Amounts with currency symbols or decimals (most reliable)
    currency_pattern = r'([₹$€£]\s*[\d,]+\.?\d*)'
    decimal_pattern = r'([\d,]+\.\d{1,2})'
    
    for pattern in [currency_pattern, decimal_pattern]:
        matches = re.finditer(pattern, line)
        for match in matches:
            match_str = match.group(1)
            clean_match = re.sub(r'[₹$€£,\s]', '', match_str)
            try:
                amount_val = float(clean_match)
                # CRITICAL: Exclude years 2000-2099
                if 2000 <= amount_val <= 2099:
                    continue
                if 0.01 <= abs(amount_val) <= 10000000:
                    amount_candidates.append((match_str, abs(amount_val), 1, match.end()))
            except:
                continue
    
    # Priority 2: If no currency/decimal found, try plain numbers (but exclude years)
    if not amount_candidates:
        number_matches = re.finditer(r'([\d,]+\.?\d*)', line)
        for match in number_matches:
            match_str = match.group(1)
            clean_match = re.sub(r'[,\s]', '', match_str)
            try:
                amount_val = float(clean_match)
                # CRITICAL: Exclude years 2000-2099
                if 2000 <= amount_val <= 2099:
                    continue
                if 0.01 <= abs(amount_val) <= 10000000:
                    # Prefer amounts at the end of line
                    amount_candidates.append((match_str, abs(amount_val), 2, match.end()))
            except:
                continue
    
    if not amount_candidates:
        return None
    
    # Sort: priority (lower better), then position (later better), then value (larger better)
    amount_candidates.sort(key=lambda x: (x[2], -x[3], -x[1]))
    amount_str = amount_candidates[0][0]
    
    # Parse amount with final validation
    try:
        amount_clean = re.sub(r'[₹$€£,\s]', '', amount_str)
        amount = float(amount_clean)
        # CRITICAL: Final check - exclude years
        if 2000 <= amount <= 2099:
            return None
    except:
        return None
    
    # Determine transaction type (debit/credit)
    line_lower = line.lower()
    if any(keyword in line_lower for keyword in ['credit', 'cr', 'deposit', 'received', 'income']):
        txn_type = 'credit'
    elif any(keyword in line_lower for keyword in ['debit', 'dr', 'withdrawal', 'paid', 'payment']):
        txn_type = 'debit'
    elif amount < 0:
        txn_type = 'debit'
        amount = abs(amount)
    else:
        txn_type = 'debit'
    
    # Extract description (everything except date and amount)
    description = line
    if date_match:
        description = description.replace(date_str, '', 1)
    if amount_str:
        description = description.replace(amount_str, '', 1)
    description = re.sub(r'\s+', ' ', description).strip()
    
    # Clean up description
    description = re.sub(r'[^\w\s\-.,()]', '', description)
    description = description.strip()
    
    # CRITICAL: Reject transactions with header/footer-like descriptions
    description_lower = description.lower()
    invalid_descriptions = [
        'date', 'transaction date', 'from to', 'description', 'amount',
        'transaction', 'particulars', 'narration', 'ref no', 'reference',
        'opening balance', 'closing balance', 'total', 'summary'
    ]
    
    # Check if description is just a header/footer word
    if description_lower in invalid_descriptions:
        return None
    
    # Check if description contains header/footer patterns
    if any(invalid in description_lower for invalid in ['transaction date', 'from to', 'date from']):
        return None
    
    # Description must have meaningful content (at least 3 characters after cleaning)
    if len(description) < 3:
        return None
    
    return {
        'date': date_obj,
        'description': description[:500],
        'amount': abs(amount),
        'type': txn_type
    }


def parse_merged_content(merged_text: str) -> pd.DataFrame:
    """
    Parse merged PDF content to extract transaction data.
    
    Args:
        merged_text: Combined text content from all PDF pages
        
    Returns:
        DataFrame with columns: date, description, amount, type
    """
    if not merged_text:
        return pd.DataFrame(columns=['date', 'description', 'amount', 'type'])
    
    transactions = []
    lines = merged_text.split('\n')
    
    print(f"Parsing {len(lines)} lines of text...")
    
    # Skip patterns for headers, footers, and non-transaction lines
    skip_patterns = [
        'page', 'statement', 'account', 'balance', '---', 
        'opening', 'closing', 'total', 'summary', 'date',
        'description', 'amount', 'debit', 'credit', 'particulars',
        'transaction', 'narration', 'ref no', 'reference', 'from to'
    ]
    
    for line in lines:
        line = line.strip()
        if not line or len(line) < 15:
            continue
        
        # Skip header/footer lines and table headers - be more strict
        line_lower = line.lower()
        
        # Skip lines that are clearly headers/footers
        if any(skip in line_lower for skip in skip_patterns):
            # Only allow if it has BOTH date AND amount AND meaningful description
            has_date = bool(re.search(r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}', line))
            has_amount = bool(re.search(r'[\d,]+\.?\d*', line))
            
            # If it's a header pattern, be very strict - skip unless it's clearly a transaction
            if not (has_date and has_amount):
                continue
            
            # Additional check: if line contains "date" or "transaction date" as standalone words, skip
            if re.search(r'\b(date|transaction date)\b', line_lower):
                # Only allow if there's substantial other content (likely a real transaction)
                words = line_lower.split()
                if len(words) <= 3:  # Too few words, likely a header
                    continue
        
        # Skip lines that are clearly not transactions
        if not re.search(r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}', line):
            continue
        
        # Skip lines that look like date ranges or headers
        if re.search(r'(date|transaction).*(from|to)', line_lower):
            continue
        
        transaction = parse_transaction_line(line)
        if transaction:
            transactions.append(transaction)
    
    if not transactions:
        print("No transactions found in the parsed content")
        return pd.DataFrame(columns=['date', 'description', 'amount', 'type'])
    
    df = pd.DataFrame(transactions)
    print(f"Extracted {len(df)} transactions from merged content")
    
    # Remove duplicates based on date, description, and amount
    df = df.drop_duplicates(subset=['date', 'description', 'amount'], keep='first')
    print(f"After removing duplicates: {len(df)} transactions")
    
    # Filter out transactions with invalid descriptions (headers/footers that slipped through)
    before_filter = len(df)
    
    # Filter out transactions with header/footer-like descriptions
    invalid_descriptions = [
        'date', 'transaction date', 'from to', 'description', 'amount',
        'transaction', 'particulars', 'narration'
    ]
    
    # Remove transactions where description is exactly one of the invalid words
    df = df[~df['description'].str.lower().isin(invalid_descriptions)]
    
    # Remove transactions where description contains header patterns
    df = df[~df['description'].str.lower().str.contains('transaction date', na=False)]
    df = df[~df['description'].str.lower().str.contains('from to', na=False)]
    df = df[~df['description'].str.lower().str.contains('date from', na=False)]
    
    after_filter = len(df)
    if before_filter != after_filter:
        print(f"Filtered out {before_filter - after_filter} invalid transactions (headers/footers)")
    
    # Sort by date (most recent first)
    df = df.sort_values('date', ascending=False).reset_index(drop=True)
    
    return df


def parse_file_to_dataframe(file_path: str) -> pd.DataFrame:
    """
    Main function to parse a PDF file:
    1. Detects all pages in the PDF
    2. Merges all pages into a single content
    3. Parses the merged content to extract transactions
    4. Returns DataFrame ready for analysis (recent transactions, monthly trends, recurring payments, etc.)
    
    Args:
        file_path: Path to the PDF file
        
    Returns:
        DataFrame with columns: date, description, amount, type
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    
    if not file_path.lower().endswith('.pdf'):
        raise ValueError(f"File must be a PDF: {file_path}")
    
    print(f"\n{'='*60}")
    print(f"Starting PDF parsing for: {file_path}")
    print(f"{'='*60}\n")
    
    # Step 1: Detect all pages
    num_pages = detect_pdf_pages(file_path)
    if num_pages == 0:
        return pd.DataFrame(columns=['date', 'description', 'amount', 'type'])
    
    # Step 2: Merge all pages into single content
    merged_text = merge_pdf_pages(file_path)
    if not merged_text:
        print("Warning: No text content extracted from PDF")
        return pd.DataFrame(columns=['date', 'description', 'amount', 'type'])
    
    # Step 3: Parse the merged content
    df = parse_merged_content(merged_text)
    
    print(f"\n{'='*60}")
    print(f"Parsing complete: {len(df)} transactions extracted")
    print(f"{'='*60}\n")
    
    return df


# Additional helper functions for linking to analysis outputs

def get_recent_transactions(df: pd.DataFrame, limit: int = 10) -> pd.DataFrame:
    """Get recent transactions from parsed DataFrame."""
    if df.empty:
        return df
    return df.head(limit)


def get_monthly_trends_data(df: pd.DataFrame) -> pd.DataFrame:
    """Prepare data for monthly trends analysis."""
    if df.empty:
        return pd.DataFrame(columns=['month', 'expenses', 'income'])
    
    df['month'] = df['date'].apply(lambda x: x.strftime('%Y-%m'))
    
    monthly_data = []
    for month in df['month'].unique():
        month_df = df[df['month'] == month]
        expenses = month_df[month_df['type'] == 'debit']['amount'].sum()
        income = month_df[month_df['type'] == 'credit']['amount'].sum()
        monthly_data.append({
            'month': month,
            'expenses': expenses,
            'income': income
        })
    
    return pd.DataFrame(monthly_data).sort_values('month')


def get_recurring_payments_data(df: pd.DataFrame, min_occurrences: int = 3) -> pd.DataFrame:
    """Identify recurring payments from parsed DataFrame."""
    if df.empty:
        return pd.DataFrame(columns=['description', 'occurrences', 'total', 'avg'])
    
    def normalize_description(text: str) -> str:
        t = (text or "").lower()
        t = re.sub(r"[a-z0-9]{6,}", " ", t)
        t = re.sub(r"[\d#*/\\_-]+", " ", t)
        noise = ["upi", "imps", "neft", "rtgs", "ref", "txn", "transaction", "utr", "dr", "cr"]
        tokens = [w for w in re.split(r"\W+", t) if len(w) >= 3 and w not in noise]
        if not tokens:
            return (text or "").strip().lower()
        return " ".join(tokens[:6])
    
    df['normalized_desc'] = df['description'].apply(normalize_description)
    
    recurring = df.groupby('normalized_desc').agg({
        'description': 'first',
        'amount': ['count', 'sum', 'mean']
    }).reset_index()
    
    recurring.columns = ['normalized_desc', 'description', 'occurrences', 'total', 'avg']
    recurring = recurring[recurring['occurrences'] >= min_occurrences]
    recurring = recurring.sort_values(['occurrences', 'total'], ascending=False)
    
    return recurring[['description', 'occurrences', 'total', 'avg']].head(50)


def get_other_analysis_data(df: pd.DataFrame) -> Dict:
    """Get other analysis data from parsed DataFrame."""
    if df.empty:
        return {
            'total_transactions': 0,
            'total_income': 0.0,
            'total_expenses': 0.0,
            'net_balance': 0.0,
            'avg_transaction': 0.0,
            'date_range': None
        }
    
    total_income = df[df['type'] == 'credit']['amount'].sum()
    total_expenses = df[df['type'] == 'debit']['amount'].sum()
    net_balance = total_income - total_expenses
    
    return {
        'total_transactions': len(df),
        'total_income': float(total_income),
        'total_expenses': float(total_expenses),
        'net_balance': float(net_balance),
        'avg_transaction': float(df['amount'].mean()),
        'date_range': {
            'start': df['date'].min().isoformat() if not df.empty else None,
            'end': df['date'].max().isoformat() if not df.empty else None
        }
    }
