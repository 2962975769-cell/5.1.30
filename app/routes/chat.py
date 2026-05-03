from flask import Blueprint, render_template, jsonify, request
from flask_login import login_required, current_user
from datetime import datetime
from app import db, socketio
from app.models import User, Message
from flask_socketio import emit, join_room, leave_room

chat = Blueprint('chat', __name__)

@chat.route('/')
@login_required
def index():
    if not current_user.family_id:
        from flask import flash, redirect, url_for
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    return render_template('chat/index.html')

@chat.route('/history')
@login_required
def get_history():
    if not current_user.family_id:
        return jsonify([])
    
    limit = request.args.get('limit', 50, type=int)
    before = request.args.get('before')
    
    query = Message.query.filter_by(family_id=current_user.family_id)
    
    if before:
        before_time = datetime.fromisoformat(before)
        query = query.filter(Message.created_at < before_time)
    
    messages = query.order_by(Message.created_at.desc()).limit(limit).all()
    messages.reverse()
    
    return jsonify([msg.to_dict() for msg in messages])

@socketio.on('join_chat')
def handle_join_chat(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    room = f'family_{current_user.family_id}'
    join_room(room)
    
    emit('user_joined', {
        'user_id': current_user.id,
        'username': current_user.username
    }, room=room)

@socketio.on('leave_chat')
def handle_leave_chat(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    room = f'family_{current_user.family_id}'
    leave_room(room)
    
    emit('user_left', {
        'user_id': current_user.id,
        'username': current_user.username
    }, room=room)

@socketio.on('send_message')
def handle_send_message(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    content = data.get('content', '').strip()
    if not content:
        return
    
    message = Message(
        sender_id=current_user.id,
        family_id=current_user.family_id,
        content=content,
        message_type='text'
    )
    
    db.session.add(message)
    db.session.commit()
    
    room = f'family_{current_user.family_id}'
    emit('new_message', message.to_dict(), room=room)

@socketio.on('typing')
def handle_typing(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    is_typing = data.get('is_typing', False)
    room = f'family_{current_user.family_id}'
    
    emit('user_typing', {
        'user_id': current_user.id,
        'username': current_user.username,
        'is_typing': is_typing
    }, room=room)

@chat.route('/private/<int:user_id>')
@login_required
def private_chat(user_id):
    recipient = User.query.get_or_404(user_id)
    
    if recipient.family_id != current_user.family_id:
        from flask import flash, redirect, url_for
        flash('无法与该用户聊天。', 'danger')
        return redirect(url_for('chat.index'))
    
    return render_template('chat/private.html', recipient=recipient)

@chat.route('/private/history/<int:user_id>')
@login_required
def get_private_history(user_id):
    limit = request.args.get('limit', 50, type=int)
    
    messages = Message.query.filter(
        ((Message.sender_id == current_user.id) & (Message.recipient_id == user_id)) |
        ((Message.sender_id == user_id) & (Message.recipient_id == current_user.id))
    ).order_by(Message.created_at.desc()).limit(limit).all()
    messages.reverse()
    
    return jsonify([msg.to_dict() for msg in messages])

@socketio.on('join_private_chat')
def handle_join_private_chat(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    recipient_id = data.get('recipient_id')
    if not recipient_id:
        return
    
    user_ids = sorted([current_user.id, recipient_id])
    room = f'private_{user_ids[0]}_{user_ids[1]}'
    join_room(room)

@socketio.on('send_private_message')
def handle_send_private_message(data):
    from flask_login import current_user
    if not current_user.is_authenticated:
        return
    
    recipient_id = data.get('recipient_id')
    content = data.get('content', '').strip()
    
    if not recipient_id or not content:
        return
    
    message = Message(
        sender_id=current_user.id,
        recipient_id=recipient_id,
        content=content,
        message_type='text'
    )
    
    db.session.add(message)
    db.session.commit()
    
    user_ids = sorted([current_user.id, recipient_id])
    room = f'private_{user_ids[0]}_{user_ids[1]}'
    
    emit('new_private_message', message.to_dict(), room=room)
