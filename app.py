from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_mail import Mail, Message
import mysql.connector
import schedule
import time
import threading
from datetime import datetime, date, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
import os

# --- App Initialization ---
app = Flask(__name__)
CORS(app)

# --- Database Configuration ---
db_config = {
    "host": "localhost",
    "user": "root",
    "password": "meera@123",
    "database": "medicine_reminder"
}

def get_db_connection():
    return mysql.connector.connect(**db_config)

# --- Mail Configuration ---
# ⚠️ Use your Gmail App Password (not your normal Gmail password)
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'dosetracker0@gmail.com'
app.config['MAIL_PASSWORD'] = 'quef tcpd krzl vept'  
mail = Mail(app)

# --- Serve Frontend Files ---
APP_ROOT = os.path.dirname(os.path.abspath(__file__))

@app.route('/')
def get_index():
    return send_from_directory(APP_ROOT, 'index.html')

@app.route('/<path:filename>')
def serve_static_files(filename):
    return send_from_directory(APP_ROOT, filename)

# ---------------------------------------------------------------------
# --- TEST EMAIL ROUTE ---
# ---------------------------------------------------------------------
@app.route('/test_email')
def test_email():
    try:
        msg = Message("Flask-Mail Test", sender=app.config['MAIL_USERNAME'], recipients=["your_email@gmail.com"])
        msg.body = "✅ Flask-Mail test successful! If you received this, email setup works."
        mail.send(msg)
        return "Email sent successfully!"
    except Exception as e:
        return f"Error: {e}"

# ---------------------------------------------------------------------
# --- 1. Register User ---
# ---------------------------------------------------------------------
@app.route('/register', methods=['POST'])
def register():
    try:
        data = request.get_json()
        name = data.get('full_name')
        email = data.get('email')
        password = data.get('password')
        username = data.get('username')
        age = data.get('age')

        if not all([name, email, password, username, age]):
            return jsonify({'message': 'Missing required fields.'}), 400

        password_hash = generate_password_hash(password)
        db = get_db_connection()
        cursor = db.cursor()
        cursor.execute(
            'INSERT INTO users (name, email, password_hash, username, age) VALUES (%s, %s, %s, %s, %s)',
            (name, email, password_hash, username, age)
        )
        db.commit()
        cursor.close()
        db.close()
        return jsonify({'message': 'User registered successfully!'}), 201

    except mysql.connector.Error as err:
        if err.errno == 1062:
            return jsonify({'message': 'Email or Username already exists.'}), 409
        return jsonify({'message': f'Database error: {err.msg}'}), 500
    except Exception as e:
        return jsonify({'message': f'Error: {e}'}), 500

# ---------------------------------------------------------------------
# --- 2. Login User ---
# ---------------------------------------------------------------------
@app.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json()
        email = data.get('email')
        password = data.get('password')

        if not all([email, password]):
            return jsonify({'message': 'Missing credentials'}), 400

        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        cursor.execute('SELECT user_id, name, password_hash FROM users WHERE email=%s', (email,))
        user = cursor.fetchone()
        cursor.close()
        db.close()

        if user and check_password_hash(user['password_hash'], password):
            return jsonify({'message': 'Login successful!', 'user_id': user['user_id'], 'name': user['name']})
        else:
            return jsonify({'message': 'Invalid email or password'}), 401
    except Exception as e:
        return jsonify({'message': f'Error: {e}'}), 500

# ---------------------------------------------------------------------
# --- 3. Add Medicine & Generate Reminders ---
# ---------------------------------------------------------------------
@app.route('/add_medicine', methods=['POST'])
def add_medicine():
    db = None
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        medicine_name = data.get('medicine_name')
        dosage = data.get('dose')
        start_date_str = data.get('start_date')
        end_date_str = data.get('end_date')
        times_per_day = data.get('times_per_day')
        morning = data.get('morning', False)
        noon = data.get('noon', False)
        night = data.get('night', False)

        if not all([user_id, medicine_name, dosage, start_date_str, end_date_str, times_per_day]):
            return jsonify({'message': 'Missing essential medicine details.'}), 400

        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute(
            'INSERT INTO medicines (user_id, medicine_name, dosage, start_date, end_date, times_per_day, schedule_morning, schedule_noon, schedule_night) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)',
            (user_id, medicine_name, dosage, start_date_str, end_date_str, times_per_day, morning, noon, night)
        )

        medicine_id = cursor.lastrowid

        REMINDER_TIMES = {
            "morning": "08:00:00",
            "noon": "16:49:00",
            "night": "23:08:00"
        }

        start_dt = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_dt = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        current_date = start_dt
        reminders_to_insert = []

        while current_date <= end_dt:
            date_str = current_date.strftime('%Y-%m-%d')
            if morning:
                reminders_to_insert.append((medicine_id, f"{date_str} {REMINDER_TIMES['morning']}"))
            if noon:
                reminders_to_insert.append((medicine_id, f"{date_str} {REMINDER_TIMES['noon']}"))
            if night:
                reminders_to_insert.append((medicine_id, f"{date_str} {REMINDER_TIMES['night']}"))
            current_date += timedelta(days=1)

        if reminders_to_insert:
            cursor.executemany("INSERT INTO reminders (medicine_id, reminder_datetime) VALUES (%s, %s)", reminders_to_insert)

        db.commit()
        cursor.close()
        db.close()
        return jsonify({'message': 'Medicine and reminders added successfully!'}), 201

    except Exception as e:
        if db: db.rollback()
        return jsonify({'message': f'Error: {e}'}), 500
    finally:
        if db and db.is_connected():
            cursor.close()
            db.close()

# ---------------------------------------------------------------------
# --- 4. Get User Medicines ---
# ---------------------------------------------------------------------
@app.route('/my_medicines/<int:user_id>', methods=['GET'])
def get_user_medicines(user_id):
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            'SELECT medicine_id, medicine_name, dosage, '
            'DATE_FORMAT(start_date, "%Y-%m-%d") AS start_date, '
            'DATE_FORMAT(end_date, "%Y-%m-%d") AS end_date, '
            'times_per_day, schedule_morning, schedule_noon, schedule_night '
            'FROM medicines WHERE user_id = %s',
            (user_id,)
        )
        medicines = cursor.fetchall()
        cursor.close()
        db.close()
        return jsonify(medicines)
    except Exception as e:
        return jsonify({'message': f'Error: {e}'}), 500

# ---------------------------------------------------------------------
# --- 5. Reminder Email Logic ---
# ---------------------------------------------------------------------
def send_email_reminder(to_email, subject, message):
    with app.app_context():
        msg = Message(subject, sender=app.config['MAIL_USERNAME'], recipients=[to_email])
        msg.body = message
        mail.send(msg)
        print(f"📧 Sent email to {to_email} | {subject}")

def check_reminders():
    db = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            "SELECT r.reminder_id, r.reminder_datetime, u.email, m.medicine_name, m.dosage "
            "FROM reminders r "
            "JOIN medicines m ON r.medicine_id = m.medicine_id "
            "JOIN users u ON m.user_id = u.user_id "
            "WHERE r.status='Pending' AND r.reminder_datetime <= %s",
            (datetime.now(),)
        )
        reminders = cursor.fetchall()
        if reminders:
            print(f"🔔 Found {len(reminders)} pending reminders at {datetime.now()}")
        for r in reminders:
            subject = f"Time for your medicine: {r['medicine_name']}"
            message = (
                f"Hello! It's time to take your medicine.\n\n"
                f"Medicine: {r['medicine_name']}\n"
                f"Dose: {r['dosage']}\n"
                f"Scheduled for: {r['reminder_datetime'].strftime('%Y-%m-%d %I:%M %p')}\n\n"
                f"- Dose Tracker App"
            )
            send_email_reminder(r['email'], subject, message)
            cursor.execute("UPDATE reminders SET status='Sent' WHERE reminder_id=%s", (r['reminder_id'],))
            db.commit()
        cursor.close()
    except Exception as e:
        print(f"⚠️ Error in check_reminders: {e}")
    finally:
        if db and db.is_connected():
            db.close()

def run_scheduler():
    print("✅ Reminder scheduler started (runs every 1 minute)...")
    schedule.every(1).minutes.do(check_reminders)
    while True:
        schedule.run_pending()
        print(f"⏳ Checking reminders at {datetime.now()} ...")
        time.sleep(60)

# ---------------------------------------------------------------------
# --- Run App ---
# ---------------------------------------------------------------------
threading.Thread(target=run_scheduler, daemon=True).start()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0')

