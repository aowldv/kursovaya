from database import Database
from datetime import date

db = Database()
db.connect()

YOUR_VK_ID = 468509669  # Ваш VK ID

print("🗑 Сбрасываем данные...")

with db.get_cursor(commit=True) as cursor:
    # Получаем user_id
    cursor.execute("SELECT user_id FROM users WHERE vk_id = %s", (YOUR_VK_ID,))
    user = cursor.fetchone()
    
    if user:
        user_id = user['user_id']
        
        # Удаляем всё
        cursor.execute("DELETE FROM habit_logs WHERE habit_id IN (SELECT habit_id FROM habits WHERE user_id = %s)", (user_id,))
        print("Логи удалены")
        
        cursor.execute("DELETE FROM streaks WHERE habit_id IN (SELECT habit_id FROM habits WHERE user_id = %s)", (user_id,))
        print("Стрики удалены")
        
        cursor.execute("DELETE FROM habits WHERE user_id = %s", (user_id,))
        print("Привычки удалены")
        
        cursor.execute("DELETE FROM health_metrics WHERE user_id = %s", (user_id,))
        print("Метрики удалены")
        
        cursor.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
        print("Пользователь удален")
    
    # Создаем пользователя заново
    cursor.execute("""
        INSERT INTO users (user_id, vk_id, first_name, last_name) 
        VALUES ((SELECT COALESCE(MAX(user_id), 0) + 1 FROM users), %s, 'Admin', 'Admin')
        RETURNING user_id
    """, (YOUR_VK_ID,))
    new_user = cursor.fetchone()
    print(f"✅ Пользователь создан с ID: {new_user['user_id']}")

print("Готово!")
db.close()