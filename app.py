from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
import json
import os

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
app.secret_key = 'any_random_string_here' 
db = SQLAlchemy(app)



# User Model
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum('Teacher', 'Student'), nullable=False)

class Test(db.Model):
    __tablename__ = 'tests'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    questions = db.relationship('Question', backref='test', lazy=True, cascade="all, delete-orphan")

class Question(db.Model):
    __tablename__ = 'questions'
    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey('tests.id', ondelete='CASCADE'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    correct_answer = db.Column(db.Text, nullable=False)

class Submission(db.Model):
    __tablename__ = 'submissions'
    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey('tests.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    answers_json = db.Column(db.Text, nullable=False)
    marks = db.Column(db.Integer, nullable=True) 
    graded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
with app.app_context():
    db.create_all()

@app.route('/')
def index():
    return redirect(url_for('signup'))

# SIGN UP PAGE
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        new_user = User(
            username=request.form.get('username'),
            email=request.form.get('email'),
            password=request.form.get('password'),
            role=request.form.get('role')
        )
        try:
            db.session.add(new_user)
            db.session.commit()
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            return f"Error: {e}"
    return render_template('Signup.html')


# LOGIN PAGE
@app.route('/login')
def login():
    return render_template('login.html')

@app.route('/api/login', methods=['POST'])
def login_api():
    data = request.get_json() 
    user = User.query.filter((User.email == data.get('email')) | (User.username == data.get('email'))).first()

    if not user or user.password != data.get('password'):
        return jsonify({"ok": False, "error": "Invalid credentials"}), 401
    
    if user.role != data.get('role'):
        return jsonify({"ok": False, "error": f"Account is registered as {user.role}"}), 403

    session['user_id'] = user.id
    session['role'] = user.role

    
    dest = url_for('teacher_dashboard') if user.role == 'Teacher' else url_for('student_dashboard')
    
    return jsonify({
        "ok": True, 
        "redirect_url": dest,
        "user": {"role": user.role, "username": user.username}
    })

# DASHBOARD
@app.route('/teacher/dashboard')
def teacher_dashboard():
    if 'user_id' not in session or session.get('role') != 'Teacher':
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    
    my_tests = Test.query.filter_by(teacher_id=user.id).all()
    
    test_ids = [t.id for t in my_tests]
    if test_ids:
        all_submissions = Submission.query.filter(Submission.test_id.in_(test_ids)).all()
    else:
        all_submissions = []
    
    return render_template('Teacherpage.html', 
                           user=user, 
                           tests=my_tests, 
                           submissions=all_submissions)

@app.route('/student/dashboard')
def student_dashboard():
    if 'user_id' not in session or session.get('role') != 'Student':
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    
    assigned_tests = db.session.query(Submission, Test, User).\
        join(Test, Submission.test_id == Test.id).\
        join(User, Test.teacher_id == User.id).\
        filter(Submission.student_id == user.id).all()
    
    return render_template('Studentpage.html', user=user, assigned_tests=assigned_tests)


    #ACCOUNT MANAGEMENT PAGE
@app.route('/accounts')
def all_accounts():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    selected_role = request.args.get('role', '')
    selected_sort = request.args.get('sort', 'name_asc')

    query = User.query

    if selected_role:
        query = query.filter(User.role == selected_role)

    if selected_sort == 'name_asc':
        query = query.order_by(User.username.asc())
    elif selected_sort == 'name_desc':
        query = query.order_by(User.username.desc())
    elif selected_sort == 'date_newest':
        query = query.order_by(User.id.desc())
    elif selected_sort == 'date_oldest':
        query = query.order_by(User.id.asc())

    accounts = query.all()
    return render_template(
        'Allaccount.html',
        accounts=accounts,
        selected_role=selected_role,
        selected_sort=selected_sort,
    )

# TEST MANAGEMENT PAGE
@app.route('/teacher/manage-test', methods=['GET', 'POST'])
@app.route('/teacher/manage-test/<int:test_id>', methods=['GET', 'POST'])
def test_management(test_id=None):
    if 'user_id' not in session or session.get('role') != 'Teacher':
        return redirect(url_for('login'))

    test = None
    if test_id:
        test = Test.query.get_or_404(test_id)

    if request.method == 'POST':
        test_title = request.form.get('test_title')
        q_texts = request.form.getlist('questions[]')
        a_texts = request.form.getlist('answers[]')

        if not test_id:
            
            test = Test(title=test_title, teacher_id=session['user_id'])
            db.session.add(test)
        else:
            
            test.title = test_title
            Question.query.filter_by(test_id=test.id).delete()
        
        try:
            db.session.flush() 
            for q_text, a_text in zip(q_texts, a_texts):
                if q_text.strip(): 
                    new_q = Question(
                        test_id=test.id, 
                        question_text=q_text, 
                        correct_answer=a_text
                    )
                    db.session.add(new_q)

            db.session.commit()
            return redirect(url_for('teacher_dashboard'))
        except Exception as e:
            db.session.rollback()
            return f"Error: {e}"
        
        
    return render_template('testmanage.html', test=test)


# Test Page
@app.route('/test-preview')
def test_preview_page():
    if 'user_id' not in session or session.get('role') != 'Teacher':
    
        return redirect(url_for('login')) 
    
    return render_template('testpage.html')


@app.route('/api/tests')
def api_get_all_tests():
    tests = Test.query.all()
    return jsonify([{"id": t.id, "title": t.title} for t in tests])


@app.route('/api/students')
def api_get_students():
    students = User.query.filter_by(role='Student').all()
    student_list = [{"id": s.id, "username": s.username} for s in students]
    
    
    current_user = User.query.get(session['user_id'])
    student_list.append({"id": current_user.id, "username": f"{current_user.username} (Self)"})
    
    return jsonify(student_list)


@app.route('/api/tests/<int:test_id>')
def api_get_test_questions(test_id):
    test = Test.query.get_or_404(test_id)
    questions = Question.query.filter_by(test_id=test_id).all()
    return jsonify({
        "id": test.id,
        "title": test.title,
        "questions": [{"id": q.id, "question_text": q.question_text} for q in questions]
    })


@app.route('/api/tests/<int:test_id>/attempts', methods=['POST'])
def api_submit_test(test_id):
    data = request.get_json()
    student_id = data.get('student_id')
    answers = data.get('answers') 

    if not student_id:
        return jsonify({"ok": False, "error": "student_id is required"}), 400

    student = User.query.get(student_id)
    if not student or student.role != 'Student':
        return jsonify({"ok": False, "error": "Selected user is not a student"}), 400

    if answers is None or not isinstance(answers, list):
        return jsonify({"ok": False, "error": "answers must be a list"}), 400

    existing = Submission.query.filter_by(test_id=test_id, student_id=student_id).first()

    def _has_submitted(sub: Submission) -> bool:
        if sub.answers_json is None:
            return False
        normalized = str(sub.answers_json).strip()
        return normalized not in ("", "[]", "null")

    if existing:
        if _has_submitted(existing):
            return jsonify({"ok": False, "error": "This student has already submitted this test."}), 409

        existing.answers_json = json.dumps(answers)
        db.session.commit()
        return jsonify({"ok": True}), 200

    new_sub = Submission(
        test_id=test_id,
        student_id=student_id,
        answers_json=json.dumps(answers)
    )

    db.session.add(new_sub)
    db.session.commit()
    return jsonify({"ok": True}), 201

@app.route('/delete-test/<int:test_id>')
def delete_test(test_id):
    if 'user_id' not in session or session.get('role') != 'Teacher':
        return redirect(url_for('login'))

    test_to_delete = Test.query.get_or_404(test_id)

    if test_to_delete.teacher_id != session['user_id']:
        return "Unauthorized", 403

    try:
        db.session.delete(test_to_delete)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return f"Error deleting test: {e}"

    return redirect(url_for('teacher_dashboard'))

#GRADING PAGE
@app.route('/grade/<int:submission_id>', methods=['GET', 'POST'])
def grade_submission(submission_id):
    if 'user_id' not in session or session.get('role') != 'Teacher':
        return redirect(url_for('login'))

    
    submission = Submission.query.get_or_404(submission_id)
    test = Test.query.get(submission.test_id)
    student = User.query.get(submission.student_id)


    if request.method == 'POST':
        try:
            
            final_marks = request.form.get('final_marks')
            
            if final_marks is not None:
                submission.marks = int(final_marks)
                submission.graded_by_id = session['user_id'] 
                
                db.session.commit()
                
                return redirect(url_for('teacher_dashboard'))
        except Exception as e:
            db.session.rollback()
            return f"Error saving grade: {e}"
    try:
        student_answers = json.loads(submission.answers_json)
    except:
        student_answers = []

    graded_data = []
    for entry in student_answers:
        question = Question.query.get(entry['question_id'])
        if question:
            graded_data.append({
                'question_text': question.question_text,
                'student_answer': entry['answer_text'],
                'correct_key': question.correct_answer 
            })

    return render_template('grading.html', 
                           submission=submission, 
                           test=test, 
                           student=student, 
                           graded_data=graded_data)

#ACTUAL TEST PAGE
@app.route('/take-test/<int:test_id>')
def take_test(test_id):
    if 'user_id' not in session or session.get('role') != 'Student':
        return redirect(url_for('login'))
        
    test = Test.query.get_or_404(test_id)
    user = User.query.get(session['user_id'])
    
    submission = Submission.query.filter_by(test_id=test_id, student_id=session['user_id']).first()

    if submission and submission.answers_json and str(submission.answers_json).strip() not in ("", "[]", "null"):
        return "You have already submitted this test.", 403

    return render_template('testpage_student.html', test=test, user=user)


if __name__ == "__main__":
    app.run(debug=True)