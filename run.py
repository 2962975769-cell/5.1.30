from app import create_app, socketio, db
from app.models import User, Family, Task, TaskAssignment, Message

app = create_app()

@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'User': User,
        'Family': Family,
        'Task': Task,
        'TaskAssignment': TaskAssignment,
        'Message': Message
    }

@app.cli.command('init-db')
def init_db():
    db.create_all()
    print('数据库初始化完成！')

@app.cli.command('create-test-data')
def create_test_data():
    family = Family.query.filter_by(name='测试家庭').first()
    if not family:
        import random
        import string
        
        invite_code = 'TEST12'
        while Family.query.filter_by(invite_code=invite_code).first():
            invite_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        
        family = Family(name='测试家庭', invite_code=invite_code)
        db.session.add(family)
        db.session.commit()
        
        user1 = User(
            username='小明',
            email='xiaoming@test.com',
            family_id=family.id,
            is_admin=True
        )
        user1.set_password('123456')
        
        user2 = User(
            username='小红',
            email='xiaohong@test.com',
            family_id=family.id
        )
        user2.set_password('123456')
        
        db.session.add(user1)
        db.session.add(user2)
        db.session.commit()
        
        from datetime import datetime, timedelta
        
        task1 = Task(
            family_id=family.id,
            name='洗碗',
            description='饭后洗碗，包括擦桌子',
            estimated_time=15,
            priority=2,
            is_recurring=True,
            recurrence_pattern='daily',
            deadline=datetime.utcnow() + timedelta(hours=6)
        )
        
        task2 = Task(
            family_id=family.id,
            name='倒垃圾',
            description='将垃圾扔到楼下垃圾桶',
            estimated_time=5,
            priority=3,
            is_recurring=True,
            recurrence_pattern='daily',
            deadline=datetime.utcnow() + timedelta(hours=3)
        )
        
        task3 = Task(
            family_id=family.id,
            name='打扫客厅',
            description='扫地、拖地、整理沙发',
            estimated_time=30,
            priority=2,
            is_recurring=True,
            recurrence_pattern='weekly',
            deadline=datetime.utcnow() + timedelta(days=2)
        )
        
        task4 = Task(
            family_id=family.id,
            name='洗衣服',
            description='使用洗衣机，晾晒衣物',
            estimated_time=45,
            priority=1,
            is_recurring=True,
            recurrence_pattern='weekly',
            deadline=datetime.utcnow() + timedelta(days=3)
        )
        
        task5 = Task(
            family_id=family.id,
            name='买菜',
            description='购买一周的蔬菜水果',
            estimated_time=60,
            priority=3,
            is_recurring=False,
            deadline=datetime.utcnow() + timedelta(hours=12)
        )
        
        db.session.add(task1)
        db.session.add(task2)
        db.session.add(task3)
        db.session.add(task4)
        db.session.add(task5)
        db.session.commit()
        
        print('测试数据创建完成！')
        print(f'家庭邀请码: {invite_code}')
        print('测试账号:')
        print('  用户名: 小明, 密码: 123456 (管理员)')
        print('  用户名: 小红, 密码: 123456')

if __name__ == '__main__':
    socketio.run(app, debug=True, host='0.0.0.0', port=5000, allow_unsafe_werkzeug=True)
