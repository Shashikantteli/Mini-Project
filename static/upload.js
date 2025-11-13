let manualEntryCounter = 0;

// Add new manual entry
function addManualEntry() {
    manualEntryCounter++;
    const container = document.getElementById('manualTransactionsContainer');
    const entryId = manualEntryCounter;
    
    const entryDiv = document.createElement('div');
    entryDiv.className = 'manual-transaction-entry';
    entryDiv.setAttribute('data-entry-id', entryId);
    
    entryDiv.innerHTML = `
        <div class="manual-form-row">
            <div class="manual-form-group">
                <label for="manualDate${entryId}">Date</label>
                <input type="date" id="manualDate${entryId}" class="manual-input" autocomplete="off" required>
            </div>
            <div class="manual-form-group">
                <label for="manualAmount${entryId}">Amount (₹)</label>
                <input type="number" id="manualAmount${entryId}" class="manual-input" step="0.01" min="0" placeholder="0.00" required>
            </div>
            <div class="manual-form-group">
                <label for="manualCategory${entryId}">Category</label>
                <select id="manualCategory${entryId}" class="manual-input" required>
                    <option value="">Select Category</option>
                    <option value="Food">Food</option>
                    <option value="Groceries">Groceries</option>
                    <option value="Travel">Travel</option>
                    <option value="Shopping">Shopping</option>
                    <option value="Utilities">Utilities</option>
                    <option value="Entertainment">Entertainment</option>
                    <option value="Rent">Rent</option>
                    <option value="Salary">Salary</option>
                    <option value="Income">Income</option>
                    <option value="Fees">Fees</option>
                    <option value="Uncategorized">Uncategorized</option>
                </select>
            </div>
            <div class="manual-form-group">
                <label for="manualType${entryId}">Type</label>
                <select id="manualType${entryId}" class="manual-input" required>
                    <option value="debit">Debit (Expense)</option>
                    <option value="credit">Credit (Income)</option>
                </select>
            </div>
            <div class="manual-form-group">
                <label for="manualDescription${entryId}">Description</label>
                <input type="text" id="manualDescription${entryId}" class="manual-input" placeholder="Transaction description">
            </div>
            <div class="manual-form-group manual-actions">
                <button type="button" class="btn btn-secondary btn-remove-entry" onclick="removeManualEntry(${entryId})">Remove</button>
            </div>
        </div>
    `;
    
    container.appendChild(entryDiv);
    
    // Show remove button for first entry if there are multiple entries
    updateRemoveButtons();
}

// Remove manual entry
function removeManualEntry(entryId) {
    const entry = document.querySelector(`[data-entry-id="${entryId}"]`);
    if (entry) {
        entry.remove();
        updateRemoveButtons();
    }
}

// Update remove buttons visibility
function updateRemoveButtons() {
    const entries = document.querySelectorAll('.manual-transaction-entry');
    entries.forEach((entry, index) => {
        const removeBtn = entry.querySelector('.btn-remove-entry');
        if (removeBtn) {
            removeBtn.style.display = entries.length > 1 ? 'block' : 'none';
        }
    });
}

// Collect manual transactions
function collectManualTransactions() {
    const entries = document.querySelectorAll('.manual-transaction-entry');
    const transactions = [];
    
    entries.forEach(entry => {
        const entryId = entry.getAttribute('data-entry-id');
        const date = document.getElementById(`manualDate${entryId}`)?.value;
        const amount = document.getElementById(`manualAmount${entryId}`)?.value;
        const category = document.getElementById(`manualCategory${entryId}`)?.value;
        const type = document.getElementById(`manualType${entryId}`)?.value;
        const description = document.getElementById(`manualDescription${entryId}`)?.value || '';
        
        if (date && amount && category && type) {
            transactions.push({
                date: date,
                amount: parseFloat(amount),
                category: category,
                type: type,
                description: description || 'Manual Entry'
            });
        }
    });
    
    return transactions;
}

document.addEventListener('DOMContentLoaded', () => {
    const fileInput = document.getElementById('fileInput');
    const fileName = document.getElementById('fileName');
    const uploadBtn = document.getElementById('uploadBtn');
    const btnText = document.getElementById('btnText');
    const statusEl = document.getElementById('uploadStatus');

    // Update file name display
    fileInput.addEventListener('change', (e) => {
        const file = e.target.files[0];
        if (file) {
            fileName.textContent = file.name;
            fileName.style.color = '#111827';
        } else {
            fileName.textContent = 'No file chosen';
            fileName.style.color = '#6b7280';
        }
    });

    // Handle upload button click
    uploadBtn.addEventListener('click', async (e) => {
        e.preventDefault();
        
        const file = fileInput.files[0];
        const manualTransactions = collectManualTransactions();
        
        // Validate: either file or manual transactions required
        if (!file && manualTransactions.length === 0) {
            showStatus('Please upload a file or add at least one manual transaction', 'error');
            return;
        }
        
        // Validate manual transactions
        const entries = document.querySelectorAll('.manual-transaction-entry');
        let hasInvalidEntry = false;
        entries.forEach(entry => {
            const entryId = entry.getAttribute('data-entry-id');
            const dateInput = document.getElementById(`manualDate${entryId}`);
            const amountInput = document.getElementById(`manualAmount${entryId}`);
            const categoryInput = document.getElementById(`manualCategory${entryId}`);
            const typeInput = document.getElementById(`manualType${entryId}`);
            
            if (dateInput && amountInput && categoryInput && typeInput) {
                if (dateInput.value && (!amountInput.value || !categoryInput.value || !typeInput.value)) {
                    hasInvalidEntry = true;
                }
            }
        });
        
        if (hasInvalidEntry) {
            showStatus('Please fill all required fields for manual transactions', 'error');
            return;
        }

        uploadBtn.disabled = true;
        btnText.textContent = 'Processing...';
        showStatus('Uploading and processing...', 'success');

        try {
            const formData = new FormData();
            
            if (file) {
                formData.append('file', file);
            }
            
            if (manualTransactions.length > 0) {
                formData.append('manual_transactions', JSON.stringify(manualTransactions));
            }

            const response = await fetch('/api/upload', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || 'Upload failed');
            }

            const msg = data.message || `Success! Processed ${data.inserted} transactions. Redirecting...`;
            showStatus(msg, 'success');
            
            // Redirect to dashboard after a short delay
            setTimeout(() => {
                window.location.href = data.redirect || '/dashboard';
            }, 1500);

        } catch (error) {
            console.error('Upload error:', error);
            showStatus(`Error: ${error.message}`, 'error');
            uploadBtn.disabled = false;
            btnText.textContent = 'Upload & Process';
        }
    });

    function showStatus(message, type) {
        statusEl.textContent = message;
        statusEl.className = `status-message ${type}`;
    }
    
    // Initialize: show remove button if multiple entries exist
    updateRemoveButtons();

    // Ensure manual date fields start blank so users can pick explicitly
    document.querySelectorAll('.manual-transaction-entry input[type="date"]').forEach(input => {
        input.value = '';
        input.setAttribute('autocomplete', 'off');
    });
});

