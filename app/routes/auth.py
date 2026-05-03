from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from app import db, socketio
from app.models import User, Family
import random
import string
import secrets

auth = Blueprint('auth', __name__)

def generate_invite_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        remember = request.form.get('remember', False)
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user, remember=remember)
            flash('登录成功！', 'success')
            
            next_page = request.args.get('next')
            return redirect(next_page or url_for('main.dashboard'))
        else:
            flash('用户名或密码错误。', 'danger')
    
    return render_template('auth/login.html')

@auth.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        family_name = request.form.get('family_name')
        invite_code = request.form.get('invite_code')
        
        if password != confirm_password:
            flash('两次输入的密码不一致。', 'danger')
            return redirect(url_for('auth.register'))
        
        if User.query.filter_by(username=username).first():
            flash('用户名已被使用。', 'danger')
            return redirect(url_for('auth.register'))
        
        if User.query.filter_by(email=email).first():
            flash('邮箱已被注册。', 'danger')
            return redirect(url_for('auth.register'))
        
        family = None
        if invite_code:
            family = Family.query.filter_by(invite_code=invite_code).first()
            if not family:
                flash('邀请码无效。', 'danger')
                return redirect(url_for('auth.register'))
        elif family_name:
            code = generate_invite_code()
            while Family.query.filter_by(invite_code=code).first():
                code = generate_invite_code()
            
            family = Family(name=family_name, invite_code=code)
            db.session.add(family)
            db.session.commit()
        
        user = User(username=username, email=email, family_id=family.id if family else None)
        user.set_password(password)
        
        if family and not family.members.first():
            user.is_admin = True
        
        db.session.add(user)
        db.session.commit()
        
        flash('注册成功！请登录。', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('auth/register.html')

@auth.route('/logout')
@login_required
def logout():
    logout_user()
    flash('您已成功登出。', 'info')
    return redirect(url_for('auth.login'))

@auth.route('/profile')
@login_required
def profile():
    return render_template('auth/profile.html', user=current_user)

@auth.route('/join-family', methods=['POST'])
@login_required
def join_family():
    invite_code = request.form.get('invite_code')
    
    family = Family.query.filter_by(invite_code=invite_code).first()
    if not family:
        flash('邀请码无效。', 'danger')
        return redirect(url_for('auth.profile'))
    
    if current_user.family_id:
        flash('您已加入一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    current_user.family_id = family.id
    db.session.commit()
    
    flash(f'成功加入家庭：{family.name}', 'success')
    return redirect(url_for('main.dashboard'))

@auth.route('/api/me', methods=['GET'])
@login_required
def api_me():
    return jsonify(current_user.to_dict())
