from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional

class HungarianAlgorithm:
    def __init__(self, users: List, tasks: List):
        self.users = users
        self.tasks = tasks
        self.n_users = len(users)
        self.n_tasks = len(tasks)
        self.user_index = {user.id: i for i, user in enumerate(users)}
        self.task_index = {task.id: j for j, task in enumerate(tasks)}
        
    def calculate_user_scores(self, user) -> Dict:
        scores = {
            'completion_rate': 0.8,
            'workload_balance': 1.0,
            'availability': 1.0
        }
        
        completion_rate = user.get_completion_rate()
        scores['completion_rate'] = max(0.3, completion_rate)
        
        current_tasks = user.tasks.filter_by(status='assigned').all()
        current_workload = sum(
            t.task.estimated_time for t in current_tasks if t.task
        )
        scores['workload_balance'] = 1.0 / (1.0 + current_workload / 60.0)
        
        return scores
    
    def calculate_task_priority(self, task) -> float:
        base_priority = task.priority
        urgency_score = task.get_urgency_score()
        time_factor = task.estimated_time / 60.0
        
        return base_priority * urgency_score * (1.0 + time_factor * 0.1)
    
    def get_user_availability_score(self, user, task) -> float:
        from app.models import CalendarEvent
        
        if not task.deadline:
            return 1.0
        
        busy_events = CalendarEvent.query.filter_by(
            user_id=user.id,
            is_busy=True
        ).all()
        
        task_duration = task.estimated_time
        deadline = task.deadline
        
        available_slots = self._find_available_slots(
            busy_events,
            task_duration,
            deadline
        )
        
        if len(available_slots) > 3:
            return 1.0
        elif len(available_slots) > 0:
            return 0.5 + (len(available_slots) * 0.15)
        else:
            return 0.1
    
    def _find_available_slots(self, busy_events, task_duration, deadline) -> List[Tuple[datetime, datetime]]:
        now = datetime.utcnow()
        slots = []
        
        start_time = now
        end_time = deadline
        
        if start_time >= end_time:
            return slots
        
        busy_periods = []
        for event in busy_events:
            if event.end_time > start_time and event.start_time < end_time:
                busy_periods.append((event.start_time, event.end_time))
        
        busy_periods.sort()
        
        current_time = start_time
        for busy_start, busy_end in busy_periods:
            if current_time < busy_start:
                gap_minutes = (busy_start - current_time).total_seconds() / 60
                if gap_minutes >= task_duration:
                    slots.append((current_time, busy_start))
            
            current_time = max(current_time, busy_end)
        
        if current_time < end_time:
            gap_minutes = (end_time - current_time).total_seconds() / 60
            if gap_minutes >= task_duration:
                slots.append((current_time, end_time))
        
        return slots
    
    def get_user_preference_score(self, user, task) -> float:
        from app.models import TaskPreference
        
        task_name_lower = task.name.lower()
        
        if '洗碗' in task_name_lower or 'dish' in task_name_lower:
            task_type = 'dishwashing'
        elif '垃圾' in task_name_lower or 'trash' in task_name_lower or 'garbage' in task_name_lower:
            task_type = 'trash'
        elif '打扫' in task_name_lower or '清洁' in task_name_lower or 'clean' in task_name_lower:
            task_type = 'cleaning'
        elif '洗衣' in task_name_lower or 'laundry' in task_name_lower:
            task_type = 'laundry'
        elif '购物' in task_name_lower or 'shop' in task_name_lower:
            task_type = 'shopping'
        elif '做饭' in task_name_lower or 'cook' in task_name_lower:
            task_type = 'cooking'
        else:
            task_type = 'general'
        
        preference = TaskPreference.query.filter_by(
            user_id=user.id,
            task_type=task_type
        ).first()
        
        if preference:
            level = preference.preference_level
            if level >= 2:
                return 1.0
            elif level >= 1:
                return 0.7
            elif level == 0:
                return 0.5
            elif level >= -1:
                return 0.3
            else:
                return 0.1
        
        return 0.5
    
    def build_cost_matrix(self) -> List[List[float]]:
        n = max(self.n_users, self.n_tasks)
        cost_matrix = [[float('inf') for _ in range(n)] for _ in range(n)]
        
        for i, user in enumerate(self.users):
            user_scores = self.calculate_user_scores(user)
            
            for j, task in enumerate(self.tasks):
                if i < self.n_users and j < self.n_tasks:
                    task_priority = self.calculate_task_priority(task)
                    availability_score = self.get_user_availability_score(user, task)
                    preference_score = self.get_user_preference_score(user, task)
                    
                    overall_score = (
                        user_scores['completion_rate'] * 0.25 +
                        user_scores['workload_balance'] * 0.25 +
                        availability_score * 0.25 +
                        preference_score * 0.15 +
                        (task_priority / 10.0) * 0.1
                    )
                    
                    cost_matrix[i][j] = 1.0 - overall_score
        
        for i in range(self.n_users, n):
            for j in range(self.n_tasks):
                cost_matrix[i][j] = 1.0
        
        for i in range(n):
            for j in range(self.n_tasks, n):
                cost_matrix[i][j] = 0.0
        
        return cost_matrix
    
    def hungarian_algorithm(self, cost_matrix: List[List[float]]) -> List[Tuple[int, int]]:
        n = len(cost_matrix)
        
        u = [0.0] * (n + 1)
        v = [0.0] * (n + 1)
        p = [0] * (n + 1)
        way = [0] * (n + 1)
        
        for i in range(1, n + 1):
            p[0] = i
            j0 = 0
            minv = [float('inf')] * (n + 1)
            used = [False] * (n + 1)
            
            while True:
                used[j0] = True
                i0 = p[j0]
                delta = float('inf')
                j1 = 0
                
                for j in range(1, n + 1):
                    if not used[j]:
                        cur = cost_matrix[i0 - 1][j - 1] - u[i0] - v[j]
                        if cur < minv[j]:
                            minv[j] = cur
                            way[j] = j0
                        if minv[j] < delta:
                            delta = minv[j]
                            j1 = j
                
                for j in range(n + 1):
                    if used[j]:
                        u[p[j]] += delta
                        v[j] -= delta
                    else:
                        minv[j] -= delta
                
                j0 = j1
                if p[j0] == 0:
                    break
            
            while True:
                j1 = way[j0]
                p[j0] = p[j1]
                j0 = j1
                if j0 == 0:
                    break
        
        assignments = []
        for j in range(1, n + 1):
            i = p[j]
            if i <= self.n_users and j <= self.n_tasks:
                assignments.append((i - 1, j - 1))
        
        return assignments
    
    def generate_assignments(self) -> List[Tuple]:
        if self.n_users == 0 or self.n_tasks == 0:
            return []
        
        cost_matrix = self.build_cost_matrix()
        
        assignments = self.hungarian_algorithm(cost_matrix)
        
        result = []
        assigned_tasks = set()
        assigned_users = set()
        
        for user_idx, task_idx in assignments:
            if user_idx < self.n_users and task_idx < self.n_tasks:
                if task_idx not in assigned_tasks and user_idx not in assigned_users:
                    user = self.users[user_idx]
                    task = self.tasks[task_idx]
                    result.append((user, task))
                    assigned_tasks.add(task_idx)
                    assigned_users.add(user_idx)
        
        if len(assigned_tasks) < self.n_tasks:
            remaining_tasks = [
                j for j in range(self.n_tasks) if j not in assigned_tasks
            ]
            
            for task_idx in remaining_tasks:
                best_user_idx = None
                best_score = -1
                
                for user_idx in range(self.n_users):
                    if user_idx in assigned_users:
                        continue
                    
                    user = self.users[user_idx]
                    task = self.tasks[task_idx]
                    
                    user_scores = self.calculate_user_scores(user)
                    availability_score = self.get_user_availability_score(user, task)
                    preference_score = self.get_user_preference_score(user, task)
                    
                    overall_score = (
                        user_scores['completion_rate'] * 0.3 +
                        user_scores['workload_balance'] * 0.3 +
                        availability_score * 0.2 +
                        preference_score * 0.2
                    )
                    
                    if overall_score > best_score:
                        best_score = overall_score
                        best_user_idx = user_idx
                
                if best_user_idx is not None:
                    user = self.users[best_user_idx]
                    task = self.tasks[task_idx]
                    result.append((user, task))
                    assigned_tasks.add(task_idx)
                    assigned_users.add(best_user_idx)
        
        return result
    
    def get_assignment_details(self, user, task) -> Dict:
        return {
            'user_id': user.id,
            'username': user.username,
            'task_id': task.id,
            'task_name': task.name,
            'estimated_time': task.estimated_time,
            'completion_rate_score': self.calculate_user_scores(user)['completion_rate'],
            'availability_score': self.get_user_availability_score(user, task),
            'preference_score': self.get_user_preference_score(user, task)
        }
