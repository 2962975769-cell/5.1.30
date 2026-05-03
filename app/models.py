from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from app import db

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    avatar = db.Column(db.String(200), default='default.png')
    family_id = db.Column(db.Integer, db.ForeignKey('family.id'))
    is_admin = db.Column(db.Boolean, default=False)
    
    tasks = db.relationship('TaskAssignment', backref='user', lazy='dynamic')
    task_preferences = db.relationship('TaskPreference', backref='user', lazy='dynamic')
    calendar_events = db.relationship('CalendarEvent', backref='user', lazy='dynamic')
    messages_sent = db.relationship('Message', foreign_keys='Message.sender_id', backref='sender', lazy='dynamic')
    messages_received = db.relationship('Message', foreign_keys='Message.recipient_id', backref='recipient', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_completion_rate(self):
        total = self.tasks.count()
        if total == 0:
            return 1.0
        completed = self.tasks.filter_by(status='completed').count()
        return completed / total
    
    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'avatar': self.avatar,
            'is_admin': self.is_admin,
            'completion_rate': self.get_completion_rate()
        }

class Family(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    invite_code = db.Column(db.String(20), unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    members = db.relationship('User', backref='family', lazy='dynamic')
    tasks = db.relationship('Task', backref='family', lazy='dynamic')
    messages = db.relationship('Message', backref='family', lazy='dynamic')
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'invite_code': self.invite_code,
            'member_count': self.members.count()
        }

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    family_id = db.Column(db.Integer, db.ForeignKey('family.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    estimated_time = db.Column(db.Integer, nullable=False)
    priority = db.Column(db.Integer, default=1)
    is_recurring = db.Column(db.Boolean, default=False)
    recurrence_pattern = db.Column(db.String(50))
    recurrence_interval = db.Column(db.Integer, default=1)
    deadline = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    assignments = db.relationship('TaskAssignment', backref='task', lazy='dynamic')
    preferences = db.relationship('TaskPreference', backref='task', lazy='dynamic')
    
    def get_urgency_score(self):
        if not self.deadline:
            return 0.0
        now = datetime.utcnow()
        time_left = (self.deadline - now).total_seconds() / 3600
        
        if time_left <= 0:
            return 1.0
        elif time_left <= 24:
            return 0.8
        elif time_left <= 48:
            return 0.6
        elif time_left <= 72:
            return 0.4
        elif time_left <= 168:
            return 0.2
        return 0.0
    
    def get_next_deadline(self):
        if not self.is_recurring or not self.deadline:
            return None
        
        pattern = self.recurrence_pattern
        interval = self.recurrence_interval or 1
        current_deadline = self.deadline
        
        if pattern == 'daily':
            return current_deadline + timedelta(days=interval)
        elif pattern == 'weekly':
            return current_deadline + timedelta(weeks=interval)
        elif pattern == 'biweekly':
            return current_deadline + timedelta(weeks=2 * interval)
        elif pattern == 'monthly':
            new_month = current_deadline.month + interval
            new_year = current_deadline.year
            if new_month > 12:
                new_year += new_month // 12
                new_month = new_month % 12
                if new_month == 0:
                    new_month = 12
            
            try:
                return current_deadline.replace(year=new_year, month=new_month)
            except ValueError:
                if new_month == 2:
                    if new_year % 4 == 0 and (new_year % 100 != 0 or new_year % 400 == 0):
                        max_day = 29
                    else:
                        max_day = 28
                    return current_deadline.replace(year=new_year, month=new_month, day=min(current_deadline.day, max_day))
                else:
                    max_day = 30 if new_month in [4, 6, 9, 11] else 31
                    return current_deadline.replace(year=new_year, month=new_month, day=min(current_deadline.day, max_day))
        
        return current_deadline
    
    def create_recurring_copy(self, commit=True):
        if not self.is_recurring:
            return None
        
        next_deadline = self.get_next_deadline()
        if not next_deadline:
            return None
        
        new_task = Task(
            family_id=self.family_id,
            name=self.name,
            description=self.description,
            estimated_time=self.estimated_time,
            priority=self.priority,
            is_recurring=self.is_recurring,
            recurrence_pattern=self.recurrence_pattern,
            recurrence_interval=self.recurrence_interval,
            deadline=next_deadline
        )
        
        db.session.add(new_task)
        
        if commit:
            db.session.commit()
        
        return new_task
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'estimated_time': self.estimated_time,
            'priority': self.priority,
            'is_recurring': self.is_recurring,
            'recurrence_pattern': self.recurrence_pattern,
            'recurrence_interval': self.recurrence_interval,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'urgency_score': self.get_urgency_score(),
            'created_at': self.created_at.isoformat()
        }

class TaskAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), default='assigned')
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    completed_at = db.Column(db.DateTime)
    is_exchangeable = db.Column(db.Boolean, default=False)
    
    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'user_id': self.user_id,
            'status': self.status,
            'assigned_at': self.assigned_at.isoformat() if self.assigned_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'is_exchangeable': self.is_exchangeable
        }

class TaskPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'))
    task_type = db.Column(db.String(50))
    preference_level = db.Column(db.Integer, default=0)
    
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'task_id': self.task_id,
            'task_type': self.task_type,
            'preference_level': self.preference_level
        }

class CalendarEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    is_busy = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'title': self.title,
            'start_time': self.start_time.isoformat(),
            'end_time': self.end_time.isoformat(),
            'is_busy': self.is_busy
        }

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    family_id = db.Column(db.Integer, db.ForeignKey('family.id'))
    content = db.Column(db.Text, nullable=False)
    message_type = db.Column(db.String(20), default='text')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)
    
    def to_dict(self):
        return {
            'id': self.id,
            'sender_id': self.sender_id,
            'recipient_id': self.recipient_id,
            'family_id': self.family_id,
            'content': self.content,
            'message_type': self.message_type,
            'created_at': self.created_at.isoformat(),
            'is_read': self.is_read,
            'sender_name': self.sender.username if self.sender else None,
            'sender_avatar': self.sender.avatar if self.sender else None
        }

class TaskExchange(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    from_assignment_id = db.Column(db.Integer, db.ForeignKey('task_assignment.id'), nullable=False)
    to_assignment_id = db.Column(db.Integer, db.ForeignKey('task_assignment.id'))
    from_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    to_user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)
    
    def to_dict(self):
        return {
            'id': self.id,
            'from_assignment_id': self.from_assignment_id,
            'to_assignment_id': self.to_assignment_id,
            'from_user_id': self.from_user_id,
            'to_user_id': self.to_user_id,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None
        }

class FairnessMetric(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    family_id = db.Column(db.Integer, db.ForeignKey('family.id'), nullable=False)
    calculated_at = db.Column(db.DateTime, default=datetime.utcnow)
    fairness_index = db.Column(db.Float, default=1.0)
    workload_distribution = db.Column(db.Text)
    
    def to_dict(self):
        return {
            'id': self.id,
            'family_id': self.family_id,
            'calculated_at': self.calculated_at.isoformat() if self.calculated_at else None,
            'fairness_index': self.fairness_index,
            'workload_distribution': self.workload_distribution
        }
