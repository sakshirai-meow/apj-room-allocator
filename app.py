from flask import Flask, render_template, request, redirect, url_for, flash
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from flask_mail import Mail, Message
import mysql.connector
from class_management import check_availability, book_slot, cancel_booking, get_confirmed_bookings, cancel_class, get_room_schedule, get_cancelled_classes, reinstate_class
from datetime import date, timedelta
import generate_weekly_schedules
import os
from dotenv import load_dotenv

load_dotenv()

from flask import send_from_directory

app = Flask(__name__)
app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_USERNAME")

mail = Mail(app)

def send_decision_email(recipient, decision):

    if decision == "approved":
        subject = "APJ Room Allocator - CR Application Approved"
        body = """
Hello,

Your request for CR access to the APJ Room Allocator
has been approved.

You can now log in using your CR credentials.

Regards,
APJ Room Allocator Team
"""

    elif decision == "rejected":
        subject = "APJ Room Allocator - CR Application Update"
        body = """
We regret to inform you that your request for CR access
to the APJ Room Allocator could not be approved.

Possible reasons for rejection include:

1. You are not the officially appointed Class Representative
   for your section.
2. The email address provided could not be verified.
3. The information submitted during registration was
   incorrect or incomplete.
4. A duplicate application was submitted.

If you believe your application was rejected by mistake,
please contact the admin for clarification.

Regards,
APJ Room Allocator Team 
"""

    message = Message(
        subject=subject,
        recipients=[recipient],
        body=body
    )

    mail.send(message)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")

@app.route("/style.css")
def serve_css():
    return send_from_directory("public", "style.css")


login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

class User(UserMixin):

    def __init__(self, user_id, username, password_hash, role):
        self.id = user_id
        self.username = username
        self.password_hash = password_hash
        self.role = role

def get_booking_date_limits():

    today = date.today()

    this_monday = today - timedelta(days=today.weekday())

    next_friday = this_monday + timedelta(days=11)

    return this_monday, next_friday



@login_manager.user_loader
def load_user(user_id):

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    query = """
    SELECT user_id, username, password_hash, role
    FROM users
    WHERE user_id = %s
    """

    cursor.execute(query, (user_id,))
    record = cursor.fetchone()

    cursor.close()
    connection.close()

    if record:
        return User(record[0], record[1], record[2], record[3])

    return None


@app.route("/")
def home():

    return render_template("index.html")

@app.route("/login", methods=["GET","POST"])
def login():

    if request.method == "POST":

        username = request.form["username"]
        password = request.form["password"]

        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", 3306)),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            ssl_ca=os.getenv("DB_SSL_CA"),
            ssl_verify_cert=True,
            ssl_verify_identity=True
        )

        cursor = connection.cursor()

        query = """
        SELECT user_id, username, password_hash, role
        FROM users
        WHERE username = %s
        """
        cursor.execute(query, (username,))
        record = cursor.fetchone()

        cursor.close()
        connection.close()

        if record and record[3] == "CR" and check_password_hash(record[2], password):

            user = User(record[0], record[1], record[2], record[3])
            login_user(user)
            flash("Login successful! Welcome, " + user.username + ".")

            return redirect(url_for("home"))

        else:
            flash("Invalid username or password.")

    return render_template("login.html")


@app.route("/request-cr-access", methods=["GET", "POST"])
def request_cr_access():

    if request.method == "POST":

        full_name = request.form["full_name"].strip()
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        class_name = request.form["class"].strip()
        password = request.form["password"]
        confirm_password = request.form["confirm_password"]

        if password != confirm_password:
            flash("Passwords do not match.")
            return redirect(url_for("request_cr_access"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("request_cr_access"))

        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", 3306)),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            ssl_ca=os.getenv("DB_SSL_CA"),
            ssl_verify_cert=True,
            ssl_verify_identity=True
        )

        cursor = connection.cursor()

        # Check whether username or email already exists
        cursor.execute("""
            SELECT user_id
            FROM users
            WHERE username = %s OR email = %s
        """, (username, email))

        existing_user = cursor.fetchone()

        if existing_user:
            cursor.close()
            connection.close()

            flash("Username or email is already registered.")
            return redirect(url_for("request_cr_access"))

        password_hash = generate_password_hash(password)

        cursor.execute("""
            INSERT INTO users
            (full_name, username, email, `class`, password_hash, role)
            VALUES (%s, %s, %s, %s, %s, 'USER')
        """, (
            full_name,
            username,
            email,
            class_name,
            password_hash
        ))

        connection.commit()

        cursor.close()
        connection.close()

        flash("Your CR access request has been submitted. Please wait for admin approval.")
        return redirect(url_for("login"))

    return render_template("request_cr_access.html")


@app.route("/admin-login", methods = ["GET", "POST"])
def admin_login():

    if request.method == "POST":

        username = request.form["username"]
        password = request.form["password"]

        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", 3306)),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            ssl_ca=os.getenv("DB_SSL_CA"),
            ssl_verify_cert=True,
            ssl_verify_identity=True
        )

        cursor = connection.cursor()
        
        query = """
        SELECT user_id, username, password_hash, role
        FROM users
        WHERE username = %s
        """
        cursor.execute(query, (username,))
        record = cursor.fetchone()

        cursor.close()
        connection.close()

        if record and record[3] == "admin" and check_password_hash(record[2], password):

            user = User(record[0], record[1], record[2], record[3])
            login_user(user)
            flash("Login successful! Welcome, " + user.username + ".")

            return redirect(url_for("admin_dashboard"))

        else:
            flash("Invalid username or password.")


    return render_template("admin_login.html")

@app.route("/admin-dashboard")
@login_required
def admin_dashboard():

    if current_user.role != "admin":

        flash("You are not authorized to access this page.")
        return redirect(url_for("home"))

    return render_template("admin_dashboard.html")

@app.route("/admin-requests")
@login_required
def admin_requests():

    if current_user.role != "admin":
        flash("You are not authorized to access this page.")
        return redirect(url_for("home"))
    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    query = """
    SELECT user_id, full_name, username, email, `class`
    FROM users
    WHERE role = 'USER'
    ORDER BY user_id DESC
    """
    cursor.execute(query)
    requests = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "admin_requests.html",
        requests=requests
    )

@app.route("/approve-request", methods=["POST"])
@login_required
def approve_request():

    if current_user.role != "admin":
        flash("You are not authorized to perform this action.")
        return redirect(url_for("home"))

    user_id = request.form["user_id"]

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    cursor.execute(
        "SELECT email FROM users WHERE user_id = %s AND role = 'USER'",
        (user_id,)
    )

    record = cursor.fetchone()

    if not record:
        flash("Request not found or already processed.")
        cursor.close()
        connection.close()
        return redirect(url_for("admin_requests"))

    applicant_email = record[0]

    query = """
    UPDATE users
    SET role = 'CR'
    WHERE user_id = %s AND role = 'USER'
    """

    cursor.execute(query, (user_id,))
    connection.commit()

    cursor.close()
    connection.close()

    try:
        send_decision_email(applicant_email, "approved")
        flash("Request approved and approval email sent!")
    except Exception:
        app.logger.exception("Approval email failed")
        flash("Request approved, but the email could not be sent.")

    return redirect(url_for("admin_requests"))

@app.route("/reject-request", methods=["POST"])
@login_required
def reject_request():

    if current_user.role != "admin":
        flash("You are not authorized to perform this action.")
        return redirect(url_for("home"))

    user_id = request.form["user_id"]

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    cursor.execute(
        "SELECT email FROM users WHERE user_id = %s AND role = 'USER'",
        (user_id,)
    )

    record = cursor.fetchone()

    if not record:
        flash("Request not found or already processed.")
        cursor.close()
        connection.close()
        return redirect(url_for("admin_requests"))

    applicant_email = record[0]

    query = """
    DELETE FROM users
    WHERE user_id = %s AND role = 'USER'
    """

    cursor.execute(query, (user_id,))
    connection.commit()

    cursor.close()
    connection.close()

    try:
        send_decision_email(applicant_email, "rejected")
        flash("Request rejected and rejection email sent!")
    except Exception:
        app.logger.exception("Rejection email failed")
        flash("Request rejected, but the email could not be sent.")

    return redirect(url_for("admin_requests"))


@app.route("/admin-users")
@login_required
def admin_users():

    if current_user.role != "admin":
        flash("You are not authorized to access this page.")
        return redirect(url_for("home"))

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    query = """
    SELECT user_id, full_name, username, email, `class`, role
    FROM users
    WHERE role = 'CR'
    ORDER BY user_id DESC
    """

    cursor.execute(query)
    users = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "admin_users.html",
        users=users
    )

@app.route("/delete-user", methods=["POST"])
@login_required
def delete_user():

    if current_user.role != "admin":
        flash("You are not authorized to perform this action.")
        return redirect(url_for("home"))

    user_id = request.form["user_id"]

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        ssl_ca=os.getenv("DB_SSL_CA"),
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    cursor = connection.cursor()

    query = """
    DELETE FROM users
    WHERE user_id = %s AND role = 'CR'
    """

    cursor.execute(query, (user_id,))
    connection.commit()

    if cursor.rowcount > 0:
        flash("CR account deleted successfully.")
    else:
        flash("User not found or cannot be deleted.")

    cursor.close()
    connection.close()

    return redirect(url_for("admin_users"))


@app.route("/logout")
@login_required
def logout():

    logout_user()
    return redirect(url_for("home"))


@app.route("/timetable", methods=["GET", "POST"])                                 
def timetable():

    if request.method == "POST":

        room = request.form["room"]

        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", 3306)),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            ssl_ca=os.getenv("DB_SSL_CA"),
            ssl_verify_cert=True,
            ssl_verify_identity=True
        )

        cursor = connection.cursor()

        query = """
        SELECT day, slot, class_info
        FROM timetable
        WHERE room = %s
        ORDER BY FIELD(day, 'Mon', 'Tue', 'Wed', 'Thu', 'Fri'), slot
        """
        cursor.execute(query, (room,))
        records = cursor.fetchall()

        days = ["Mon", "Tue", "Wed", "Thu", "Fri"]

        timetable_grid = {}

        for record in records:
            day = record[0]
            slot = record[1]
            class_info = record[2]

            if slot not in timetable_grid:
                timetable_grid[slot] = {}

            timetable_grid[slot][day] = class_info or "Free"

        slots = sorted(
            timetable_grid.keys(),
            key=lambda x: int(x.split()[0][1:])
        )

        cursor.close()
        connection.close()

        return render_template(
            "timetable.html",
            records=records,
            selected_room=room,
            days=days,
            slots=slots,
            timetable_grid=timetable_grid
        )

    return render_template("timetable.html")


    

@app.route("/availability", methods=["GET","POST"])
def availability():

    if request.method == "POST":

        availability_date = request.form["date"]
        slot = request.form["slot"]

        available_rooms = check_availability(availability_date, slot)

        return render_template(
            "availability.html",
            available_rooms=available_rooms,
            selected_date=availability_date,
            selected_slot=slot
        )

    return render_template("availability.html")


@app.route("/book", methods=["GET", "POST"])
@login_required
def book():

    min_date, max_date = get_booking_date_limits()

    if request.method == "POST":

        room = request.form["room"]
        booking_date = request.form["date"]
        slot = request.form["slot"]
        purpose = request.form["purpose"]

        selected_date = date.fromisoformat(booking_date)

        if not min_date <= selected_date <= max_date:

            flash("You can only book dates within this week's and next week's schedule.")
            return redirect(url_for("book"))

        booker_name = current_user.username

        success, message = book_slot(
            room, booking_date, slot, purpose, booker_name
        )

        flash(message)
        return redirect(url_for("book"))

    return render_template(
        "book.html",
        min_date=min_date.isoformat(),
        max_date=max_date.isoformat()
    )

@app.route("/cancel-booking")
@login_required
def cancel_booking_page():

    bookings = get_confirmed_bookings()

    return render_template(
        "cancel_booking.html",
        bookings=bookings
    )

@app.route("/cancel-booking-action", methods=["POST"])
@login_required
def cancel_booking_action():

    room = request.form["room"]
    booking_date = request.form["date"]
    slot = request.form["slot"]

    success, message = cancel_booking(room, booking_date, slot)

    flash(message)

    return redirect(url_for("cancel_booking_page"))


@app.route("/cancel-class")
@login_required
def cancel_class_page():
    min_date, max_date = get_booking_date_limits()

    room = request.args.get("room")
    selected_date = request.args.get("date")

    classes = []

    if room and selected_date:
        selected_date_obj = date.fromisoformat(selected_date)

        if not min_date <= selected_date_obj <= max_date:
            flash("Please select a date within the current and next week's schedule.")
            return redirect(url_for("cancel_class_page"))

        schedule = get_room_schedule(room, selected_date)
        classes = [row for row in schedule if row[2] == "class"]

    return render_template(
        "cancel_class.html",
        classes=classes,
        room=room,
        selected_date=selected_date,
        min_date=min_date.isoformat(),
        max_date=max_date.isoformat()
    )

@app.route("/cancel-class-action", methods=["POST"])
@login_required
def cancel_class_action():
    room = request.form["room"]
    cancellation_date = request.form["date"]
    slot = request.form["slot"]

    success, message = cancel_class(room, cancellation_date, slot)

    flash(message)

    return redirect(url_for(
        "cancel_class_page",
        room=room,
        date=cancellation_date
    ))


@app.route("/reinstate-class")
@login_required
def reinstate_class_page():

    min_date, max_date = get_booking_date_limits()

    room = request.args.get("room")
    selected_date = request.args.get("date")

    cancelled_classes = []

    if room and selected_date:
        selected_date_obj = date.fromisoformat(selected_date)

        if not min_date <= selected_date_obj <= max_date:
            flash("Please select a date within the current and next week's schedule.")
            return redirect(url_for("reinstate_class_page"))

        cancelled_classes = get_cancelled_classes(
            room, selected_date_obj
        )

    return render_template(
        "reinstate_class.html",
        cancelled_classes=cancelled_classes,
        room=room,
        selected_date=selected_date,
        min_date=min_date.isoformat(),
        max_date=max_date.isoformat()
    )

@app.route("/reinstate-class-action", methods=["POST"])
@login_required
def reinstate_class_action():

    room = request.form["room"]
    reinstatement_date = date.fromisoformat(request.form["date"])
    slot = request.form["slot"]

    success, message = reinstate_class(room, reinstatement_date, slot)

    flash(message)

    return redirect(url_for(
        "reinstate_class_page",
        room=room,
        date=reinstatement_date.isoformat()
    ))

if __name__ == "__main__":

    generate_weekly_schedules.main()
    app.run(debug=False, use_reloader=False)