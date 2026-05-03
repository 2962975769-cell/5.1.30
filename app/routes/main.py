from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from app import db
from app.models import User, Family, Task, TaskAssignment, Message, FairnessMetric

main = Blueprint('main', __name__)

@main.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('auth.login'))

@main.route('/dashboard')
@login_required
def dashboard():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    family = Family.query.get(current_user.family_id)
    
    my_tasks = TaskAssignment.query.filter_by(
        user_id=current_user.id,
        status='assigned'
    ).join(Task).order_by(Task.deadline.asc().nullslast()).all()
    
    pending_exchanges = []
    exchange_requests = []
    
    stats = {
        'total_tasks': 0,
        'completed_tasks': 0,
        'pending_tasks': 0,
        'fairness_index': 1.0,
        'total_members': family.members.count() if family else 1
    }
    
    if family:
        all_tasks = Task.query.filter_by(family_id=family.id).all()
        all_assignments = TaskAssignment.query.join(Task).filter(
            Task.family_id == family.id
        ).all()
        
        stats['total_tasks'] = len(all_assignments)
        stats['completed_tasks'] = len([a for a in all_assignments if a.status == 'completed'])
        stats['pending_tasks'] = len([a for a in all_assignments if a.status == 'assigned'])
        
        latest_metric = FairnessMetric.query.filter_by(
            family_id=family.id
        ).order_by(FairnessMetric.calculated_at.desc()).first()
        
        if latest_metric:
            stats['fairness_index'] = latest_metric.fairness_index
        else:
            members = list(family.members.all())
            workloads = []
            for member in members:
                member_assignments = TaskAssignment.query.filter_by(
                    user_id=member.id,
                    status='completed'
                ).all()
                total_time = sum(a.task.estimated_time for a in member_assignments if a.task)
                workloads.append(total_time)
            
            if sum(workloads) == 0:
                stats['fairness_index'] = 1.0
            else:
                import json
                mean = sum(workloads) / len(workloads)
                variance = sum((w - mean) ** 2 for w in workloads) / len(workloads)
                max_workload = max(workloads) if workloads else 1
                
                if max_workload == 0:
                    stats['fairness_index'] = 1.0
                else:
                    cv = (variance ** 0.5) / mean if mean > 0 else 0
                    stats['fairness_index'] = max(0, 1 - cv)
                
                metric = FairnessMetric(
                    family_id=family.id,
                    fairness_index=stats['fairness_index'],
                    workload_distribution=json.dumps({
                        'members': [m.username for m in members],
                        'workloads': workloads
                    })
                )
                db.session.add(metric)
                db.session.commit()
    
    recent_messages = []
    if family:
        recent_messages = Message.query.filter_by(
            family_id=family.id,
            message_type='text'
        ).order_by(Message.created_at.desc()).limit(10).all()
        recent_messages.reverse()
    
    return render_template(
        'main/dashboard.html',
        family=family,
        my_tasks=my_tasks,
        stats=stats,
        recent_messages=recent_messages
    )

@main.route('/calendar')
@login_required
def calendar():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    return render_template('main/calendar.html')

@main.route('/analytics')
@login_required
def analytics():
    if not current_user.family_id:
        flash('请先加入或创建一个家庭。', 'warning')
        return redirect(url_for('auth.profile'))
    
    family = Family.query.get(current_user.family_id)
    
    return render_template('main/analytics.html', family=family)
