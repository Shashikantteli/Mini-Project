from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from werkzeug.utils import secure_filename
from functools import wraps
import os
import time
import pandas as pd

from db import init_db, get_session
from models import Transaction, User, UploadHistory
from werkzeug.security import generate_password_hash, check_password_hash
from parse import parse_file_to_dataframe
from analysis import (
    categorize_dataframe,
    compute_summary,
    compute_category_totals,
    compute_monthly_trends,
    compute_recurring_payments,
)

# Use environment override for uploads directory when available.
UPLOAD_DIR = os.getenv("UPLOAD_DIR")
# Use /tmp for uploads on Vercel (serverless), otherwise use local uploads directory.
# Vercel's filesystem is read-only except for /tmp.
if not UPLOAD_DIR:
    if os.path.exists("/tmp"):
        UPLOAD_DIR = "/tmp/uploads"
    else:
        UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def create_app():
    app = Flask(__name__)

    # Configuration values with sensible defaults for local development.
    is_production = os.getenv("FLASK_ENV") == "production" or os.getenv("VERCEL_ENV") == "production"
    secret_key = os.getenv("SECRET_KEY") or os.getenv("FLASK_SECRET_KEY")
    if not secret_key:
        secret_key = "dev-secret-key"
        if is_production:
            print(
                "Warning: SECRET_KEY not set. Using an insecure default key. "
                "Set SECRET_KEY environment variable in production."
            )

    app.config["SECRET_KEY"] = secret_key
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    app.config["SESSION_COOKIE_SECURE"] = (
        os.getenv("SESSION_COOKIE_SECURE", "1" if is_production else "0") == "1"
    )
    app.config["SESSION_COOKIE_SAMESITE"] = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")

    init_db()

    def login_required(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            return f(*args, **kwargs)
        return decorated_function

    @app.route("/")
    def index():
        if "user_id" in session:
            return redirect(url_for("dashboard"))
        return render_template("landing.html", cache_buster=int(time.time()))

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()
            if not username or not password:
                return render_template("signup.html", error="Username and password required", cache_buster=int(time.time()))
            session_db = get_session()
            try:
                existing = session_db.query(User).filter(User.username == username).first()
                if existing:
                    return render_template("signup.html", error="Username already exists", cache_buster=int(time.time()))
                user = User(username=username, password_hash=generate_password_hash(password))
                session_db.add(user)
                session_db.commit()
                session["user_id"] = user.id
                return redirect(url_for("upload_page"))
            finally:
                session_db.close()
        return render_template("signup.html", cache_buster=int(time.time()))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()
            session_db = get_session()
            try:
                user = session_db.query(User).filter(User.username == username).first()
                if not user or not check_password_hash(user.password_hash, password):
                    return render_template("login.html", error="Invalid credentials", cache_buster=int(time.time()))
                session["user_id"] = user.id
                return redirect(url_for("upload_page"))
            finally:
                session_db.close()
        return render_template("login.html", cache_buster=int(time.time()))

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/upload")
    @login_required
    def upload_page():
        return render_template("upload.html", cache_buster=int(time.time()))

    @app.route("/api/upload", methods=["POST"])
    @login_required
    def upload_file():
        from datetime import datetime
        import json
        
        file = None
        filename = None
        original_filename = None
        path = None
        file_size = 0
        file_type = None
        
        # Check if file is provided
        if "file" in request.files:
            file = request.files["file"]
            if file.filename != "":
                # Create unique filename with timestamp to avoid overwrites
                timestamp = int(time.time() * 1000)
                original_filename = secure_filename(file.filename)
                name, ext = os.path.splitext(original_filename)
                filename = f"{name}_{timestamp}{ext}"
                path = os.path.join(UPLOAD_DIR, filename)
                file.save(path)
                
                # Get file info
                file_size = os.path.getsize(path)
                file_type = ext.lower().lstrip('.')

        # Get manual transactions if provided
        manual_transactions = []
        if "manual_transactions" in request.form:
            try:
                manual_transactions = json.loads(request.form.get("manual_transactions", "[]"))
            except json.JSONDecodeError:
                manual_transactions = []

        # Validate: either file or manual transactions required
        if not file or file.filename == "":
            if not manual_transactions:
                return jsonify({"error": "Please upload a file or add at least one manual transaction"}), 400

        session_db = get_session()
        current_user_id = session.get("user_id")
        
        try:
            inserted = 0
            skipped = 0
            df = pd.DataFrame()
            
            # Process file if provided
            if file and file.filename != "":
                try:
                    # Parse the file
                    df = parse_file_to_dataframe(path)
                    
                    if not df.empty:
                        # Categorize transactions
                        df = categorize_dataframe(df)
                except Exception as e:
                    import traceback
                    error_msg = str(e)
                    print(f"File parsing error: {error_msg}")
                    print(traceback.format_exc())
                    # Continue with manual transactions even if file parsing fails
                    if not manual_transactions:
                        return jsonify({"error": f"Failed to parse file: {error_msg}"}), 500

            # Per requirement: replace previous data for this account on each upload
            # Only delete if we have transactions to process
            if current_user_id is not None and (not df.empty or manual_transactions):
                session_db.query(Transaction).filter(Transaction.user_id == current_user_id).delete()
                session_db.commit()

            # Process file transactions
            for _, row in df.iterrows():
                try:
                    # Ensure date and amount are valid
                    if pd.isna(row.get("date")) or pd.isna(row.get("amount")):
                        skipped += 1
                        continue
                        
                    txn_hash = Transaction.compute_hash(
                        row["date"], 
                        str(row.get("description", "")).strip(), 
                        float(row["amount"]),
                        user_id=current_user_id
                    )
                    
                    # Check if transaction already exists (shouldn't happen after delete, but just in case)
                    exists = session_db.query(Transaction).filter_by(txn_hash=txn_hash, user_id=current_user_id).first()
                    if exists:
                        skipped += 1
                        continue
                    
                    # Create new transaction
                    txn = Transaction(
                        date=row["date"],
                        description=str(row.get("description", "")).strip()[:500],  # Limit description length
                        amount=float(row["amount"]),
                        txn_type=row.get("type", "debit"),
                        category=row.get("category", "Uncategorized"),
                        txn_hash=txn_hash,
                        user_id=current_user_id,
                    )
                    session_db.add(txn)
                    inserted += 1
                except Exception as e:
                    # Skip problematic rows but continue processing
                    skipped += 1
                    print(f"Error processing row: {e}")
                    continue

            # Process manual transactions
            for manual_txn in manual_transactions:
                try:
                    # Parse date
                    txn_date = datetime.strptime(manual_txn.get("date"), "%Y-%m-%d").date()
                    amount = float(manual_txn.get("amount", 0))
                    category = manual_txn.get("category", "Uncategorized")
                    txn_type = manual_txn.get("type", "debit")
                    description = manual_txn.get("description", "Manual Entry").strip()[:500]
                    
                    if amount <= 0:
                        skipped += 1
                        continue
                    
                    # Compute hash for manual transaction
                    txn_hash = Transaction.compute_hash(
                        txn_date,
                        description,
                        amount,
                        user_id=current_user_id
                    )
                    
                    # Check if transaction already exists
                    exists = session_db.query(Transaction).filter_by(txn_hash=txn_hash, user_id=current_user_id).first()
                    if exists:
                        skipped += 1
                        continue
                    
                    # Create new transaction
                    txn = Transaction(
                        date=txn_date,
                        description=description,
                        amount=amount,
                        txn_type=txn_type,
                        category=category,
                        txn_hash=txn_hash,
                        user_id=current_user_id,
                    )
                    session_db.add(txn)
                    inserted += 1
                except Exception as e:
                    skipped += 1
                    print(f"Error processing manual transaction: {e}")
                    continue
            
            # Save upload history if file was uploaded
            if file and file.filename != "":
                upload_history = UploadHistory(
                    user_id=current_user_id,
                    filename=filename,
                    original_filename=original_filename,
                    file_path=path,
                    file_size=file_size,
                    file_type=file_type,
                    transaction_count=inserted,
                    status="completed"
                )
                session_db.add(upload_history)
            
            session_db.commit()
            
            message = f"Successfully processed {inserted} new transactions"
            if skipped > 0:
                message += f" ({skipped} duplicates or invalid rows skipped)"
            
            return jsonify({
                "status": "ok", 
                "inserted": inserted,
                "skipped": skipped,
                "total_rows": len(df) + len(manual_transactions),
                "message": message,
                "redirect": url_for("dashboard")
            })
        except Exception as e:
            session_db.rollback()
            import traceback
            error_msg = str(e)
            print(f"Upload error: {error_msg}")
            print(traceback.format_exc())
            # Save failed upload history if file was provided
            if file and file.filename != "":
                try:
                    upload_history = UploadHistory(
                        user_id=current_user_id,
                        filename=filename,
                        original_filename=original_filename,
                        file_path=path,
                        file_size=file_size,
                        file_type=file_type,
                        transaction_count=0,
                        status="failed"
                    )
                    session_db.add(upload_history)
                    session_db.commit()
                except:
                    pass
            return jsonify({"error": f"Failed to process: {error_msg}"}), 500
        finally:
            session_db.close()

    @app.route("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html", cache_buster=int(time.time()))

    @app.route("/api/summary")
    @login_required
    def api_summary():
        session_db = get_session()
        try:
            data = compute_summary(session_db, user_id=session.get("user_id"))
            return jsonify(data)
        finally:
            session_db.close()

    @app.route("/api/category_spend")
    @login_required
    def api_category_spend():
        session_db = get_session()
        try:
            data = compute_category_totals(session_db, user_id=session.get("user_id"))
            return jsonify(data)
        finally:
            session_db.close()

    @app.route("/api/monthly_trends")
    @login_required
    def api_monthly_trends():
        session_db = get_session()
        try:
            data = compute_monthly_trends(session_db, user_id=session.get("user_id"))
            return jsonify(data)
        finally:
            session_db.close()

    @app.route("/api/recurring")
    @login_required
    def api_recurring():
        session_db = get_session()
        try:
            data = compute_recurring_payments(session_db, user_id=session.get("user_id"))
            return jsonify(data)
        finally:
            session_db.close()

    @app.route("/api/transactions")
    @login_required
    def api_transactions():
        session_db = get_session()
        try:
            txns = (
                session_db.query(Transaction)
                .filter(Transaction.user_id == session.get("user_id"))
                .order_by(Transaction.date.desc())
                .all()
            )
            return jsonify([
                {
                    "id": t.id,
                    "date": t.date.strftime("%Y-%m-%d"),
                    "description": t.description,
                    "amount": t.amount,
                    "type": t.txn_type,
                    "category": t.category,
                }
                for t in txns
            ])
        finally:
            session_db.close()

    @app.route("/profile")
    @login_required
    def user_profile():
        return render_template("user_profile.html", cache_buster=int(time.time()))

    @app.route("/api/user/profile")
    @login_required
    def api_user_profile():
        session_db = get_session()
        try:
            user = session_db.query(User).filter(User.id == session.get("user_id")).first()
            if not user:
                return jsonify({"error": "User not found"}), 404
            
            return jsonify({
                "id": user.id,
                "username": user.username,
                "email": user.email or "",
                "full_name": user.full_name or "",
                "phone": user.phone or "",
                "gender": user.gender or "",
            })
        finally:
            session_db.close()

    @app.route("/api/user/profile", methods=["PUT", "POST"])
    @login_required
    def update_user_profile():
        session_db = get_session()
        try:
            user = session_db.query(User).filter(User.id == session.get("user_id")).first()
            if not user:
                return jsonify({"error": "User not found"}), 404
            
            data = request.get_json() if request.is_json else request.form
            
            if "email" in data:
                user.email = data["email"].strip() if data["email"] else None
            if "full_name" in data:
                user.full_name = data["full_name"].strip() if data["full_name"] else None
            if "phone" in data:
                user.phone = data["phone"].strip() if data["phone"] else None
            if "gender" in data:
                user.gender = data["gender"].strip() if data["gender"] else None
            
            session_db.commit()
            
            return jsonify({
                "status": "success",
                "message": "Profile updated successfully",
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email or "",
                    "full_name": user.full_name or "",
                    "phone": user.phone or "",
                    "gender": user.gender or "",
                }
            })
        except Exception as e:
            session_db.rollback()
            return jsonify({"error": str(e)}), 500
        finally:
            session_db.close()

    @app.route("/api/user/uploads")
    @login_required
    def api_user_uploads():
        session_db = get_session()
        try:
            uploads = (
                session_db.query(UploadHistory)
                .filter(UploadHistory.user_id == session.get("user_id"))
                .order_by(UploadHistory.uploaded_at.desc())
                .all()
            )
            return jsonify([
                {
                    "id": u.id,
                    "filename": u.original_filename,
                    "file_type": u.file_type,
                    "file_size": u.file_size,
                    "transaction_count": u.transaction_count,
                    "status": u.status,
                    "uploaded_at": u.uploaded_at.strftime("%Y-%m-%d %H:%M:%S") if u.uploaded_at else None,
                }
                for u in uploads
            ])
        finally:
            session_db.close()

    @app.route("/api/user/uploads/<int:upload_id>", methods=["DELETE"])
    @login_required
    def delete_upload(upload_id):
        session_db = get_session()
        try:
            upload = session_db.query(UploadHistory).filter(
                UploadHistory.id == upload_id,
                UploadHistory.user_id == session.get("user_id")
            ).first()
            
            if not upload:
                return jsonify({"error": "Upload not found"}), 404
            
            # Delete the file if it exists
            if os.path.exists(upload.file_path):
                try:
                    os.remove(upload.file_path)
                except:
                    pass
            
            session_db.delete(upload)
            session_db.commit()
            
            return jsonify({"status": "success", "message": "Upload deleted successfully"})
        except Exception as e:
            session_db.rollback()
            return jsonify({"error": str(e)}), 500
        finally:
            session_db.close()

    return app


# Create app instance - needed for Vercel serverless functions
app = create_app()

# Export for Vercel
# Vercel looks for 'app' or 'application' variable
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
