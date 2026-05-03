from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from app import db
from app.models import User, Family, Task, TaskAssignment, CalendarEvent, FairnessMetric, TaskExchange
import json

api = Blueprint('api', __name__)

@api.route('/tasks')
@login_required
def get_tasks():
    if not current_user.family_id:
        return jsonify({'error': 'No family'}), 400
    
    status = request.args.get('status', 'all')
    
    query = Task.query.filter_by(family_id=current_user.family_id)
    
    if status == 'unassigned':
        assigned_ids = db.session.query(TaskAssignment.task_id).filter(
            TaskAssignment.status == 'assigned'
        ).subquery()
        query = query.filter(Task.id.notin_(assigned_ids))
    
    tasks = query.order_by(Task.deadline.asc().nullslast()).all()
    
    return jsonify([task.to_dict() for task in tasks])

@api.route('/assignments')
@login_required
def get_assignments():
    if not current_user.family_id:
        return jsonify({'error': 'No family'}), 400
    
    user_id = request.args.get('user_id', current_user.id)
    status = request.args.get('status', 'all')
    
    query = TaskAssignment.query
    
    if user_id:
        query = query.filter_by(user_id=int(user_id))
    else:
        query = query.join(Task).filter(Task.family_id == current_user.family_id)
    
    if status != 'all':
        query = query.filter_by(status=status)
    
    assignments = query.all()
    
    result = []
    for a in assignments:
        data = a.to_dict()
        data['task'] = a.task.to_dict()
        data['user'] = a.user.to_dict() if a.user else None
        result.append(data)
    
    return jsonify(result)

@api.route('/calendar/events')
@login_required
def get_calendar_events():
    user_id = request.args.get('user_id', current_user.id)
    start_str = request.args.get('start')
    end_str = request.args.get('end')
    
    query = CalendarEvent.query.filter_by(user_id=int(user_id))
    
    if start_str:
        start = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
        query = query.filter(CalendarEvent.start_time >= start)
    
    if end_str:
        end = datetime.fromisoformat(end_str.replace('Z', '+00:00'))
        query = query.filter(CalendarEvent.end_time <= end)
    
    events = query.all()
    
    return jsonify([event.to_dict() for event in events])

@api.route('/calendar/events', methods=['POST'])
@login_required
def create_calendar_event():
    data = request.get_json()
    
    event = CalendarEvent(
        user_id=current_user.id,
        title=data.get('title', 'Event'),
        start_time=datetime.fromisoformat(data['start_time'].replace('Z', '+00:00')),
        end_time=datetime.fromisoformat(data['end_time'].replace('Z', '+00:00')),
        is_busy=data.get('is_busy', True)
    )
    
    db.session.add(event)
    db.session.commit()
    
    return jsonify(event.to_dict()), 201

@api.route('/fairness/dashboard')
@login_required
def get_fairness_dashboard():
    if not current_user.family_id:
        return jsonify({'error': 'No family'}), 400
    
    family = Family.query.get(current_user.family_id)
    members = list(family.members.all())
    
    workload_data = []
    contribution_data = []
    completion_rates = []
    
    for member in members:
        assignments = TaskAssignment.query.filter_by(
            user_id=member.id,
            status='completed'
        ).all()
        
        total_time = sum(a.task.estimated_time for a in assignments if a.task)
        total_tasks = len(assignments)
        completion_rate = member.get_completion_rate()
        
        workload_data.append({
            'name': member.username,
            'total_time': total_time,
            'total_tasks': total_tasks
        })
        
        contribution_data.append({
            'name': member.username,
            'value': total_time
        })
        
        completion_rates.append({
            'name': member.username,
            'rate': completion_rate * 100
        })
    
    latest_metric = FairnessMetric.query.filter_by(
        family_id=family.id
    ).order_by(FairnessMetric.calculated_at.desc()).first()
    
    fairness_index = latest_metric.fairness_index if latest_metric else 1.0
    
    return jsonify({
        'fairness_index': fairness_index,
        'workload_data': workload_data,
        'contribution_data': contribution_data,
        'completion_rates': completion_rates,
        'members': [m.to_dict() for m in members]
    })

@api.route('/fairness/calculate', methods=['POST'])
@login_required
def calculate_fairness():
    if not current_user.family_id:
        return jsonify({'error': 'No family'}), 400
    
    family = Family.query.get(current_user.family_id)
    members = list(family.members.all())
    
    workloads = []
    for member in members:
        assignments = TaskAssignment.query.filter_by(
            user_id=member.id,
            status='completed'
        ).all()
        
        total_time = sum(a.task.estimated_time for a in assignments if a.task)
        workloads.append(total_time)
    
    if sum(workloads) == 0:
        fairness_index = 1.0
    else:
        mean = sum(workloads) / len(workloads)
        variance = sum((w - mean) ** 2 for w in workloads) / len(workloads)
        max_workload = max(workloads) if workloads else 1
        
        if max_workload == 0:
            fairness_index = 1.0
        else:
            cv = (variance ** 0.5) / mean if mean > 0 else 0
            fairness_index = max(0, 1 - cv)
    
    metric = FairnessMetric(
        family_id=family.id,
        fairness_index=fairness_index,
        workload_distribution=json.dumps({
            'members': [m.username for m in members],
            'workloads': workloads
        })
    )
    
    db.session.add(metric)
    db.session.commit()
    
    return jsonify({
        'fairness_index': fairness_index,
        'workload_distribution': {
            'members': [m.username for m in members],
            'workloads': workloads
        }
    })

@api.route('/exchanges/pending')
@login_required
def get_pending_exchanges():
    if not current_user.family_id:
        return jsonify([])
    
    pending_exchanges = TaskExchange.query.filter(
        TaskExchange.status == 'pending',
        TaskExchange.expires_at > datetime.utcnow()
    ).join(TaskExchange.from_assignment).join(Task).filter(
        Task.family_id == current_user.family_id
    ).all()
    
    result = []
    for exchange in pending_exchanges:
        assignment = exchange.from_assignment
        if assignment:
            task = assignment.task
            from_user = User.query.get(exchange.from_user_id)
            
            result.append({
                'exchange_id': exchange.id,
                'task': task.to_dict() if task else None,
                'from_user': from_user.to_dict() if from_user else None,
                'created_at': exchange.created_at.isoformat() if exchange.created_at else None,
                'expires_at': exchange.expires_at.isoformat() if exchange.expires_at else None
            })
    
    return jsonify(result)

@api.route('/exchanges/<int:exchange_id>/accept', methods=['POST'])
@login_required
def accept_exchange(exchange_id):
    exchange = TaskExchange.query.get_or_404(exchange_id)
    
    if exchange.status != 'pending':
        return jsonify({'error': 'Exchange not available'}), 400
    
    if exchange.expires_at and exchange.expires_at < datetime.utcnow():
        return jsonify({'error': 'Exchange expired'}), 400
    
    if exchange.from_user_id == current_user.id:
        return jsonify({'error': 'Cannot accept your own exchange'}), 400
    
    old_assignment = exchange.from_assignment
    
    if old_assignment:
        old_user_id = old_assignment.user_id
        
        my_pending = TaskAssignment.query.filter_by(
            user_id=current_user.id,
            status='assigned',
            is_exchangeable=True
        ).first()
        
        if my_pending:
            my_pending.user_id = old_user_id
            my_pending.is_exchangeable = False
            exchange.to_assignment_id = my_pending.id
        
        old_assignment.user_id = current_user.id
        old_assignment.is_exchangeable = False
        
        exchange.status = 'accepted'
        exchange.to_user_id = current_user.id
        
        db.session.commit()
        
        from app import socketio
        socketio.emit('exchange_accepted', {
            'exchange_id': exchange.id,
            'from_user_id': exchange.from_user_id,
            'to_user_id': current_user.id,
            'task_name': old_assignment.task.name
        }, room=f'family_{current_user.family_id}')
        
        return jsonify({'success': True})
    
    return jsonify({'error': 'Assignment not found'}), 404

@api.route('/exchanges/<int:exchange_id>/decline', methods=['POST'])
@login_required
def decline_exchange(exchange_id):
    exchange = TaskExchange.query.get_or_404(exchange_id)
    
    if exchange.status != 'pending':
        return jsonify({'error': 'Exchange not available'}), 400
    
    if exchange.from_user_id == current_user.id:
        exchange.status = 'cancelled'
    else:
        exchange.status = 'declined'
    
    if exchange.from_assignment:
        exchange.from_assignment.is_exchangeable = False
    
    db.session.commit()
    
    from app import socketio
    socketio.emit('exchange_declined', {
        'exchange_id': exchange.id,
        'from_user_id': exchange.from_user_id,
        'declined_by': current_user.id,
        'status': exchange.status
    }, room=f'family_{current_user.family_id}')
    
    return jsonify({'success': True, 'status': exchange.status})

@api.route('/exchanges/<int:exchange_id>/cancel', methods=['POST'])
@login_required
def cancel_exchange(exchange_id):
    exchange = TaskExchange.query.get_or_404(exchange_id)
    
    if exchange.status != 'pending':
        return jsonify({'error': 'Exchange not available'}), 400
    
    if exchange.from_user_id != current_user.id:
        return jsonify({'error': 'Not authorized to cancel this exchange'}), 403
    
    exchange.status = 'cancelled'
    
    if exchange.from_assignment:
        exchange.from_assignment.is_exchangeable = False
    
    db.session.commit()
    
    from app import socketio
    socketio.emit('exchange_cancelled', {
        'exchange_id': exchange.id,
        'from_user_id': exchange.from_user_id
    }, room=f'family_{current_user.family_id}')
    
    return jsonify({'success': True})
