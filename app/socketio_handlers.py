from flask import session
from flask_login import current_user
from flask_socketio import emit, join_room, leave_room, disconnect
from app import socketio, db
from app.models import User, Task, TaskAssignment, Message, TaskExchange
from datetime import datetime

connected_users = {}

@socketio.on('connect')
def handle_connect():
    if not current_user.is_authenticated:
        disconnect()
        return False
    
    if current_user.family_id:
        room = f'family_{current_user.family_id}'
        join_room(room)
        
        from flask import request
        connected_users[current_user.id] = request.sid
        
        emit('user_online', {
            'user_id': current_user.id,
            'username': current_user.username
        }, room=room)

@socketio.on('disconnect')
def handle_disconnect():
    if current_user.is_authenticated and current_user.family_id:
        room = f'family_{current_user.family_id}'
        leave_room(room)
        
        if current_user.id in connected_users:
            del connected_users[current_user.id]
        
        emit('user_offline', {
            'user_id': current_user.id,
            'username': current_user.username
        }, room=room)

@socketio.on('join_family_room')
def handle_join_family_room(data):
    if not current_user.is_authenticated:
        return
    
    if current_user.family_id:
        room = f'family_{current_user.family_id}'
        join_room(room)
        
        emit('joined_room', {
            'room': room,
            'user_id': current_user.id
        })

@socketio.on('leave_family_room')
def handle_leave_family_room(data):
    if not current_user.is_authenticated:
        return
    
    if current_user.family_id:
        room = f'family_{current_user.family_id}'
        leave_room(room)
        
        emit('left_room', {
            'room': room,
            'user_id': current_user.id
        })

@socketio.on('task_created')
def handle_task_created(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    
    emit('new_task_notification', {
        'task_name': data.get('task_name', 'New Task'),
        'task_id': data.get('task_id'),
        'created_by': current_user.username,
        'message': f'{current_user.username} 创建了新任务: {data.get("task_name", "New Task")}'
    }, room=room)

@socketio.on('task_assignment_updated')
def handle_task_assignment_updated(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    
    assignment_id = data.get('assignment_id')
    if assignment_id:
        assignment = TaskAssignment.query.get(assignment_id)
        if assignment and assignment.task:
            emit('assignment_update', {
                'assignment_id': assignment_id,
                'task_name': assignment.task.name,
                'user_id': assignment.user_id,
                'status': assignment.status,
                'is_exchangeable': assignment.is_exchangeable
            }, room=room)

@socketio.on('send_task_message')
def handle_send_task_message(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    task_id = data.get('task_id')
    content = data.get('content', '').strip()
    
    if not content:
        return
    
    message = Message(
        sender_id=current_user.id,
        family_id=current_user.family_id,
        content=content,
        message_type='task_comment'
    )
    
    db.session.add(message)
    db.session.commit()
    
    task = Task.query.get(task_id) if task_id else None
    
    emit('task_comment', {
        'message': message.to_dict(),
        'task_name': task.name if task else None,
        'task_id': task_id
    }, room=room)

@socketio.on('request_task_swap')
def handle_request_task_swap(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    
    my_assignment_id = data.get('my_assignment_id')
    target_assignment_id = data.get('target_assignment_id')
    
    my_assignment = TaskAssignment.query.get(my_assignment_id)
    target_assignment = TaskAssignment.query.get(target_assignment_id) if target_assignment_id else None
    
    if not my_assignment or my_assignment.user_id != current_user.id:
        return
    
    exchange = TaskExchange(
        from_assignment_id=my_assignment_id,
        to_assignment_id=target_assignment_id,
        from_user_id=current_user.id,
        to_user_id=target_assignment.user_id if target_assignment else None,
        status='pending'
    )
    
    my_assignment.is_exchangeable = True
    
    db.session.add(exchange)
    db.session.commit()
    
    emit('swap_request', {
        'exchange_id': exchange.id,
        'from_task': my_assignment.task.name if my_assignment.task else None,
        'to_task': target_assignment.task.name if target_assignment and target_assignment.task else None,
        'from_user': current_user.username,
        'to_user': target_assignment.user.username if target_assignment and target_assignment.user else None
    }, room=room)

@socketio.on('accept_swap')
def handle_accept_swap(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    exchange_id = data.get('exchange_id')
    
    exchange = TaskExchange.query.get(exchange_id)
    if not exchange or exchange.status != 'pending':
        return
    
    if exchange.to_user_id and exchange.to_user_id != current_user.id:
        return
    
    from_assignment = exchange.from_assignment
    to_assignment = exchange.to_assignment
    
    if not from_assignment:
        return
    
    if to_assignment:
        temp_user_id = from_assignment.user_id
        from_assignment.user_id = to_assignment.user_id
        to_assignment.user_id = temp_user_id
        
        from_assignment.is_exchangeable = False
        to_assignment.is_exchangeable = False
    else:
        from_assignment.user_id = current_user.id
        from_assignment.is_exchangeable = False
    
    exchange.status = 'accepted'
    db.session.commit()
    
    emit('swap_accepted', {
        'exchange_id': exchange_id,
        'from_task': from_assignment.task.name if from_assignment.task else None,
        'to_task': to_assignment.task.name if to_assignment and to_assignment.task else None,
        'accepted_by': current_user.username
    }, room=room)

@socketio.on('reject_swap')
def handle_reject_swap(data):
    if not current_user.is_authenticated or not current_user.family_id:
        return
    
    room = f'family_{current_user.family_id}'
    exchange_id = data.get('exchange_id')
    
    exchange = TaskExchange.query.get(exchange_id)
    if not exchange:
        return
    
    exchange.status = 'rejected'
    
    from_assignment = exchange.from_assignment
    if from_assignment:
        from_assignment.is_exchangeable = False
    
    db.session.commit()
    
    emit('swap_rejected', {
        'exchange_id': exchange_id,
        'rejected_by': current_user.username
    }, room=room)

@socketio.on('ping')
def handle_ping():
    emit('pong', {'timestamp': datetime.utcnow().isoformat()})

def get_connected_users():
    return list(connected_users.keys())

def is_user_online(user_id):
    return user_id in connected_users
