from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
import pandas as pd
import joblib
import hashlib
from datetime import datetime

app = Flask(__name__)
app.secret_key = "waterhealth2026secret"


def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="root",
        database="health_monitor"
    )


def init_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100),
            email VARCHAR(100) UNIQUE,
            password VARCHAR(255),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            temperature FLOAT, dissolved_oxygen FLOAT, ph FLOAT,
            bod FLOAT, fs FLOAT, nitrate FLOAT, fc FLOAT,
            tc FLOAT, conductivity FLOAT, wqi FLOAT,
            turbidity FLOAT, solids FLOAT,
            cholera_risk VARCHAR(10), typhoid_risk VARCHAR(10),
            diarrhea_risk VARCHAR(10), hepatitisa_risk VARCHAR(10),
            dysentery_risk VARCHAR(10), giardiasis_risk VARCHAR(10),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    conn.commit()
    cursor.close()
    conn.close()


model = joblib.load("model.pkl")
scaler = joblib.load("scaler.pkl")
feature_cols = joblib.load("feature_columns.pkl")

diseases = ["Cholera", "Typhoid", "Diarrhea", "Hepatitis A", "Dysentery", "Giardiasis"]
risk_levels = ["Low", "Medium", "High"]


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = hashlib.sha256(request.form['password'].encode()).hexdigest()

        try:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (name, email, password) VALUES (%s, %s, %s)",
                (name, email, password)
            )
            conn.commit()
            cursor.close()
            conn.close()

            flash("Account created! Please login.", "success")
            return redirect(url_for('login'))

        except mysql.connector.IntegrityError:
            flash("Email already registered.", "error")

    return render_template('signup.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = hashlib.sha256(request.form['password'].encode()).hexdigest()

        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM users WHERE email=%s AND password=%s",
            (email, password)
        )
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user:
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            return redirect(url_for('upload'))
        else:
            flash("Invalid credentials.", "error")

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/upload')
def upload():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('upload.html', user_name=session.get('user_name'))


@app.route('/predict', methods=['POST'])
def predict():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    input_data = {
        "Temperature": float(request.form['Temperature']),
        "Dissolved Oxygen": float(request.form['Dissolved Oxygen']),
        "pH": float(request.form['pH']),
        "Bio-Chemical Oxygen Demand (mg/L)": float(request.form['BOD']),
        "Faecal Streptococci (MPN/ 100 mL)": float(request.form['FS']),
        "Nitrate (mg/ L)": float(request.form['Nitrate']),
        "Faecal Coliform (MPN/ 100 mL)": float(request.form['FC']),
        "Total Coliform (MPN/ 100 mL)": float(request.form['TC']),
        "Conductivity (mho/ Cm)": float(request.form['Conductivity']),
        "WQI": float(request.form['WQI']),
        "Turbidity": float(request.form['Turbidity']),
        "Solids": float(request.form['Solids'])
    }

    for col in feature_cols:
        if col not in input_data:
            input_data[col] = 0

    sample = pd.DataFrame([input_data])[feature_cols]
    sample_scaled = scaler.transform(sample)
    prediction = model.predict(sample_scaled)

    results = []
    risk_map = {}

    for disease, value in zip(diseases, prediction[0]):
        level = risk_levels[value]
        results.append({
            "disease": disease,
            "risk": level,
            "value": int(value)
        })
        risk_map[disease] = level

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO predictions
        (user_id, temperature, dissolved_oxygen, ph, bod, fs, nitrate, fc, tc,
         conductivity, wqi, turbidity, solids,
         cholera_risk, typhoid_risk, diarrhea_risk, hepatitisa_risk, dysentery_risk, giardiasis_risk)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (
        session['user_id'],
        input_data["Temperature"],
        input_data["Dissolved Oxygen"],
        input_data["pH"],
        input_data["Bio-Chemical Oxygen Demand (mg/L)"],
        input_data["Faecal Streptococci (MPN/ 100 mL)"],
        input_data["Nitrate (mg/ L)"],
        input_data["Faecal Coliform (MPN/ 100 mL)"],
        input_data["Total Coliform (MPN/ 100 mL)"],
        input_data["Conductivity (mho/ Cm)"],
        input_data["WQI"],
        input_data["Turbidity"],
        input_data["Solids"],
        risk_map["Cholera"],
        risk_map["Typhoid"],
        risk_map["Diarrhea"],
        risk_map["Hepatitis A"],
        risk_map["Dysentery"],
        risk_map["Giardiasis"]
    ))
    conn.commit()
    cursor.close()
    conn.close()

    return render_template(
        'result.html',
        results=results,
        user_name=session.get('user_name')
    )


@app.route('/history')
def history():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT * FROM predictions
        WHERE user_id=%s
        ORDER BY created_at DESC
    """, (session['user_id'],))
    records = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        'history.html',
        records=records,
        user_name=session.get('user_name')
    )


@app.route('/analysis')
def analysis():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('analysis.html', user_name=session.get('user_name'))

# -----------------------------
# Admin Routes
# -----------------------------
@app.route('/admin-login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        if username == 'admin' and password == 'admin':
            session['admin_logged_in'] = True
            session['admin_name'] = 'Admin'
            flash("Admin login successful.", "success")
            return redirect(url_for('admin_dashboard'))
        else:
            flash("Invalid admin credentials.", "error")

    return render_template('admin_login.html')


@app.route('/admin-dashboard')
def admin_dashboard():
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))

    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM users ORDER BY created_at DESC")
    users = cursor.fetchall()

    cursor.execute("""
        SELECT p.*, u.name AS user_name, u.email AS user_email
        FROM predictions p
        JOIN users u ON p.user_id = u.id
        ORDER BY p.created_at DESC
    """)
    all_predictions = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) AS total_users FROM users")
    total_users = cursor.fetchone()['total_users']

    cursor.execute("SELECT COUNT(*) AS total_predictions FROM predictions")
    total_predictions = cursor.fetchone()['total_predictions']

    cursor.close()
    conn.close()

    return render_template(
        'admin_dashboard.html',
        users=users,
        all_predictions=all_predictions,
        total_users=total_users,
        total_predictions=total_predictions
    )


@app.route('/admin/delete-user/<int:user_id>', methods=['POST'])
def delete_user_admin(user_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM predictions WHERE user_id=%s", (user_id,))
    cursor.execute("DELETE FROM users WHERE id=%s", (user_id,))

    conn.commit()
    cursor.close()
    conn.close()

    flash("User and related prediction records deleted successfully.", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/delete-record/<int:record_id>', methods=['POST'])
def delete_record_admin(record_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM predictions WHERE id=%s", (record_id,))
    conn.commit()
    cursor.close()
    conn.close()

    flash("Prediction record deleted successfully.", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/admin-logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    session.pop('admin_name', None)
    flash("Admin logged out successfully.", "success")
    return redirect(url_for('index'))


if __name__ == '__main__':
    init_db()
    app.run(debug=True)