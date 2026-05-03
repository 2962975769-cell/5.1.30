from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from app import db, socketio
from app.models import User, Family, Task, TaskAssignment, TaskPreference, TaskExchange
from app.utils.hungarian import HungarianAlgorithm
import json

tasks = Blueprint('tasks', __name__)

@tasks.route('/')
@login_required
def list_tasks():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    family = Family.query.get(current_user.family_id)
    
    tasks = Task.query.filter_by(family_id=family.id).order_by(Task.deadline.asc().nullslast()).all()
    my_assignments = TaskAssignment.query.filter_by(user_id=current_user.id).all()
    my_task_ids = {a.task_id for a in my_assignments}
    
    return render_template(
        'tasks/list.html',
        tasks=tasks,
        my_task_ids=my_task_ids,
        family=family
    )

@tasks.route('/create', methods=['GET', 'POST'])
@login_required
def create_task():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    if request.method == 'POST':
        name = request.form.get('name')
        description = request.form.get('description', '')
        estimated_time = int(request.form.get('estimated_time', 30))
        priority = int(request.form.get('priority', 1))
        is_recurring = request.form.get('is_recurring') == 'on'
        recurrence_pattern = request.form.get('recurrence_pattern', 'weekly')
        recurrence_interval = int(request.form.get('recurrence_interval', 1))
        deadline_str = request.form.get('deadline')
        deadline = datetime.fromisoformat(deadline_str) if deadline_str else None
        
        task = Task(
            family_id=current_user.family_id,
            name=name,
            description=description,
            estimated_time=estimated_time,
            priority=priority,
            is_recurring=is_recurring,
            recurrence_pattern=recurrence_pattern if is_recurring else None,
            recurrence_interval=recurrence_interval if is_recurring else 1,
            deadline=deadline
        )
        
        db.session.add(task)
        db.session.commit()
        
        flash(f'任务 "{name}" 创建成功！', 'success')
        
        if request.form.get('auto_assign') == 'on':
            return redirect(url_for('tasks.auto_assign', task_id=task.id))
        
        return redirect(url_for('tasks.list_tasks'))
    
    return render_template('tasks/create.html')

@tasks.route('/<int:task_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_task(task_id):
    task = Task.query.get_or_404(task_id)
    
    if task.family_id != current_user.family_id:
        flash('您没有权限编辑此任务。', 'danger')
        return redirect(url_for('tasks.list_tasks'))
    
    if request.method == 'POST':
        task.name = request.form.get('name', task.name)
        task.description = request.form.get('description', task.description)
        task.estimated_time = int(request.form.get('estimated_time', task.estimated_time))
        task.priority = int(request.form.get('priority', task.priority))
        task.is_recurring = request.form.get('is_recurring') == 'on'
        task.recurrence_pattern = request.form.get('recurrence_pattern', task.recurrence_pattern) if task.is_recurring else None
        task.recurrence_interval = int(request.form.get('recurrence_interval', task.recurrence_interval)) if task.is_recurring else 1
        
        deadline_str = request.form.get('deadline')
        if deadline_str:
            task.deadline = datetime.fromisoformat(deadline_str)
        
        db.session.commit()
        flash('任务更新成功！', 'success')
        return redirect(url_for('tasks.list_tasks'))
    
    return render_template('tasks/edit.html', task=task)

@tasks.route('/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    task = Task.query.get_or_404(task_id)
    
    if task.family_id != current_user.family_id:
        flash('您没有权限删除此任务。', 'danger')
        return redirect(url_for('tasks.list_tasks'))
    
    TaskAssignment.query.filter_by(task_id=task.id).delete()
    TaskPreference.query.filter_by(task_id=task.id).delete()
    
    db.session.delete(task)
    db.session.commit()
    
    flash('任务已删除。', 'success')
    return redirect(url_for('tasks.list_tasks'))

@tasks.route('/<int:task_id>/claim', methods=['POST'])
@login_required
def claim_task(task_id):
    task = Task.query.get_or_404(task_id)
    
    if task.family_id != current_user.family_id:
        flash('您没有权限认领此任务。', 'danger')
        return redirect(url_for('tasks.list_tasks'))
    
    existing_assignment = TaskAssignment.query.filter_by(
        task_id=task.id,
        status='assigned'
    ).first()
    
    if existing_assignment:
        flash('此任务已被他人认领。', 'warning')
        return redirect(url_for('tasks.list_tasks'))
    
    assignment = TaskAssignment(
        task_id=task.id,
        user_id=current_user.id,
        status='assigned'
    )
    
    db.session.add(assignment)
    db.session.commit()
    
    socketio.emit('task_claimed', {
        'task_id': task.id,
        'task_name': task.name,
        'user_id': current_user.id,
        'username': current_user.username
    }, room=f'family_{current_user.family_id}')
    
    flash('任务认领成功！', 'success')
    return redirect(url_for('tasks.list_tasks'))

@tasks.route('/assignments/<int:assignment_id>/complete', methods=['POST'])
@login_required
def complete_task(assignment_id):
    assignment = TaskAssignment.query.get_or_404(assignment_id)
    
    if assignment.user_id != current_user.id:
        flash('您没有权限完成此任务。', 'danger')
        return redirect(url_for('main.dashboard'))
    
    assignment.status = 'completed'
    assignment.completed_at = datetime.utcnow()
    
    new_task = None
    if assignment.task and assignment.task.is_recurring:
        new_task = assignment.task.create_recurring_copy(commit=False)
        
        if new_task:
            existing_assignment = TaskAssignment.query.filter_by(
                task_id=assignment.task.id,
                user_id=assignment.user_id
            ).first()
            
            if existing_assignment:
                new_assignment = TaskAssignment(
                    task_id=new_task.id,
                    user_id=existing_assignment.user_id,
                    status='assigned'
                )
                db.session.add(new_assignment)
    
    db.session.commit()
    
    socketio.emit('task_completed', {
        'assignment_id': assignment.id,
        'task_name': assignment.task.name,
        'user_id': current_user.id,
        'username': current_user.username
    }, room=f'family_{current_user.family_id}')
    
    if new_task:
        socketio.emit('recurring_task_created', {
            'task_id': new_task.id,
            'task_name': new_task.name,
            'deadline': new_task.deadline.isoformat() if new_task.deadline else None
        }, room=f'family_{current_user.family_id}')
        
        flash(f'任务已完成！已自动创建下一周期任务：{new_task.name}', 'success')
    else:
        flash('任务已标记为完成！', 'success')
    
    return redirect(url_for('main.dashboard'))

@tasks.route('/assignments/<int:assignment_id>/exchange', methods=['POST'])
@login_required
def request_exchange(assignment_id):
    assignment = TaskAssignment.query.get_or_404(assignment_id)
    
    if assignment.user_id != current_user.id:
        flash('您没有权限交换此任务。', 'danger')
        return redirect(url_for('main.dashboard'))
    
    exchange = TaskExchange(
        from_assignment_id=assignment.id,
        from_user_id=current_user.id,
        status='pending',
        expires_at=datetime.utcnow() + timedelta(hours=24)
    )
    
    assignment.is_exchangeable = True
    
    db.session.add(exchange)
    db.session.commit()
    
    socketio.emit('exchange_requested', {
        'exchange_id': exchange.id,
        'task_name': assignment.task.name,
        'from_user_id': current_user.id,
        'username': current_user.username
    }, room=f'family_{current_user.family_id}')
    
    flash('已发布任务交换请求，等待他人响应。', 'success')
    return redirect(url_for('main.dashboard'))

@tasks.route('/auto-assign')
@login_required
def auto_assign_all():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    unassigned_tasks = Task.query.filter_by(family_id=current_user.family_id).filter(
        ~Task.assignments.any(TaskAssignment.status == 'assigned')
    ).all()
    
    if not unassigned_tasks:
        flash('没有需要分配的任务。', 'info')
        return redirect(url_for('tasks.list_tasks'))
    
    family_members = User.query.filter_by(family_id=current_user.family_id).all()
    
    algorithm = HungarianAlgorithm(family_members, unassigned_tasks)
    assignments = algorithm.generate_assignments()
    
    for user, task in assignments:
        assignment = TaskAssignment(
            task_id=task.id,
            user_id=user.id,
            status='assigned'
        )
        db.session.add(assignment)
    
    db.session.commit()
    
    socketio.emit('tasks_assigned', {
        'count': len(assignments),
        'assignments': [
            {'task_name': t.name, 'username': u.username}
            for u, t in assignments
        ]
    }, room=f'family_{current_user.family_id}')
    
    flash(f'成功自动分配 {len(assignments)} 个任务！', 'success')
    return redirect(url_for('tasks.list_tasks'))

@tasks.route('/api/available')
@login_required
def api_available_tasks():
    if not current_user.family_id:
        return jsonify([])
    
    assigned_task_ids = db.session.query(TaskAssignment.task_id).filter(
        TaskAssignment.status == 'assigned'
    ).subquery()
    
    available_tasks = Task.query.filter(
        Task.family_id == current_user.family_id,
        Task.id.notin_(assigned_task_ids)
    ).order_by(Task.deadline.asc().nullslast()).all()
    
    return jsonify([task.to_dict() for task in available_tasks])

@tasks.route('/api/preferences', methods=['GET', 'POST'])
@login_required
def api_task_preferences():
    if request.method == 'POST':
        data = request.get_json()
        task_type = data.get('task_type')
        preference_level = data.get('preference_level', 0)
        
        pref = TaskPreference.query.filter_by(
            user_id=current_user.id,
            task_type=task_type
        ).first()
        
        if pref:
            pref.preference_level = preference_level
        else:
            pref = TaskPreference(
                user_id=current_user.id,
                task_type=task_type,
                preference_level=preference_level
            )
            db.session.add(pref)
        
        db.session.commit()
        return jsonify({'success': True, 'preference': pref.to_dict()})
    
    prefs = TaskPreference.query.filter_by(user_id=current_user.id).all()
    return jsonify([p.to_dict() for p in prefs])
