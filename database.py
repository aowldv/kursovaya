import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime, date, timedelta
from config import DB_CONFIG
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Database:
    def __init__(self):
        self.conn = None
        
    def connect(self):
        """Установка соединения с БД"""
        try:
            self.conn = psycopg2.connect(**DB_CONFIG)
            logger.info(f"Database connected successfully to {DB_CONFIG['database']}")
            self._init_tables()
        except Exception as e:
            logger.error(f"Database connection error: {e}")
            raise
    
    def _init_tables(self):
        """Создание таблиц, если они не существуют"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    vk_id INTEGER UNIQUE NOT NULL,
                    first_name VARCHAR(100),
                    last_name VARCHAR(100),
                    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    timezone INTEGER DEFAULT 3,
                    notification_time TIME DEFAULT '09:00:00'
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS habits (
                    habit_id SERIAL PRIMARY KEY,
                    user_id BIGINT REFERENCES users(user_id) ON DELETE CASCADE,
                    habit_name VARCHAR(100) NOT NULL,
                    habit_type VARCHAR(50),
                    target_value NUMERIC(10,2),
                    unit VARCHAR(20),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_active BOOLEAN DEFAULT TRUE
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS habit_logs (
                    log_id SERIAL PRIMARY KEY,
                    habit_id INTEGER REFERENCES habits(habit_id) ON DELETE CASCADE,
                    log_date DATE NOT NULL,
                    actual_value NUMERIC(10,2),
                    is_completed BOOLEAN DEFAULT FALSE,
                    notes TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(habit_id, log_date)
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS streaks (
                    streak_id SERIAL PRIMARY KEY,
                    habit_id INTEGER REFERENCES habits(habit_id) ON DELETE CASCADE,
                    current_streak INTEGER DEFAULT 0,
                    longest_streak INTEGER DEFAULT 0,
                    last_completed_date DATE
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    reminder_id SERIAL PRIMARY KEY,
                    user_id BIGINT REFERENCES users(user_id) ON DELETE CASCADE,
                    reminder_time TIME NOT NULL,
                    is_enabled BOOLEAN DEFAULT TRUE,
                    reminder_days INTEGER[] DEFAULT ARRAY[1,2,3,4,5,6,7]
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS health_metrics (
                    metric_id SERIAL PRIMARY KEY,
                    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
                    metric_date DATE NOT NULL,
                    systolic INTEGER CHECK (systolic BETWEEN 60 AND 250),
                    diastolic INTEGER CHECK (diastolic BETWEEN 40 AND 150),
                    weight NUMERIC(5,1),
                    mood_score INTEGER CHECK (mood_score BETWEEN 1 AND 10),
                    energy_score INTEGER CHECK (energy_score BETWEEN 1 AND 10),
                    sleep_quality INTEGER CHECK (sleep_quality BETWEEN 1 AND 10),
                    stress_level INTEGER CHECK (stress_level BETWEEN 1 AND 10),
                    pulse INTEGER CHECK (pulse BETWEEN 40 AND 200),
                    temperature NUMERIC(3,1) CHECK (temperature BETWEEN 35 AND 42),
                    notes TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, metric_date)
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_profile (
                    profile_id SERIAL PRIMARY KEY,
                    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
                    birth_year INTEGER CHECK (birth_year BETWEEN 1920 AND 2010),
                    gender VARCHAR(1) CHECK (gender IN ('M', 'F')),
                    height INTEGER CHECK (height BETWEEN 100 AND 250),
                    initial_weight NUMERIC(5,1),
                    target_weight NUMERIC(5,1),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_habit_logs_user ON habit_logs(habit_id, log_date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_habits_user ON habits(user_id, is_active)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_health_metrics_user_date ON health_metrics(user_id, metric_date)")
            
            logger.info("Database tables initialized successfully")
    @contextmanager
    def get_cursor(self, commit=False):
        """Контекстный менеджер для курсора"""
        cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cursor
            if commit:
                self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            cursor.close()
    
    def register_user(self, user_id, vk_id, first_name, last_name):
        """Регистрация нового пользователя"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s", (vk_id,))
            existing = cursor.fetchone()
            
            if existing:
                return existing
            
            cursor.execute("""
                INSERT INTO users (user_id, vk_id, first_name, last_name)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (vk_id) DO NOTHING
                RETURNING user_id
            """, (user_id, vk_id, first_name, last_name))
            
            result = cursor.fetchone()
            if result:
                return result
            else:
                cursor.execute("SELECT user_id FROM users WHERE vk_id = %s", (vk_id,))
                return cursor.fetchone()
    
    def get_user(self, user_id):
        """Получение информации о пользователе"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM users WHERE user_id = %s OR vk_id = %s", (user_id, user_id))
            return cursor.fetchone()
    
    def get_all_habits(self):
        """Получение списка всех предустановленных привычек"""
        return [
            # Физическая активность
            {'name': 'Утренняя зарядка', 'type': 'activity', 'emoji': '🏃‍♂️', 'target': None, 'unit': None},
            {'name': 'Прогулка (30+ мин)', 'type': 'activity', 'emoji': '🚶‍♀️', 'target': 30, 'unit': 'минут'},
            {'name': 'Тренировка', 'type': 'activity', 'emoji': '💪', 'target': None, 'unit': None},
            {'name': 'Растяжка/йога', 'type': 'activity', 'emoji': '🧘', 'target': None, 'unit': None},
            
            # Вода и питание
            {'name': 'Пить воду (1,5+ литра)', 'type': 'water', 'emoji': '💧', 'target': 2, 'unit': 'литра'},
            {'name': 'Отказ от сладких напитков', 'type': 'nutrition', 'emoji': '🥤❌', 'target': None, 'unit': None},
            {'name': 'Полезный завтрак', 'type': 'nutrition', 'emoji': '🍳', 'target': None, 'unit': None},
            {'name': 'Контроль КБЖУ', 'type': 'nutrition', 'emoji': '🍲', 'target': None, 'unit': None},
            {'name': 'Овощи/фрукты', 'type': 'nutrition', 'emoji': '🥗', 'target': None, 'unit': None},
            
            # Сон
            {'name': 'Сон 7-8 часов', 'type': 'sleep', 'emoji': '😴', 'target': 7, 'unit': 'часов'},
            {'name': 'Отход ко сну до 23:00', 'type': 'sleep', 'emoji': '🌙', 'target': 23, 'unit': 'часов'},
            
            # Ментальное здоровье
            {'name': 'Медитация (10+ мин)', 'type': 'mental', 'emoji': '🧠', 'target': 10, 'unit': 'минут'},
            {'name': 'Чтение книг (20+ мин)', 'type': 'mental', 'emoji': '📚', 'target': 20, 'unit': 'минут'},
            {'name': 'Дневник благодарности', 'type': 'mental', 'emoji': '📓', 'target': None, 'unit': None},
            
            # Медицинское
            {'name': 'Принимать лекарства', 'type': 'medical', 'emoji': '💊', 'target': None, 'unit': None},
            {'name': 'Контролировать давление', 'type': 'medical', 'emoji': '🩺', 'target': None, 'unit': None},
            
            # Отказ от вредных привычек
            {'name': 'Не пить алкоголь', 'type': 'avoid', 'emoji': '🍷❌', 'target': None, 'unit': None},
            {'name': 'Не курить', 'type': 'avoid', 'emoji': '🚬❌', 'target': None, 'unit': None},
        ]
    def save_user_profile(self, user_id, profile_data):
        """Сохранение профиля пользователя"""
        with self.get_cursor(commit=True) as cursor:
            # Проверяем, существует ли профиль
            cursor.execute("SELECT profile_id FROM user_profile WHERE user_id = %s", (user_id,))
            existing = cursor.fetchone()
            
            if existing:
                # Обновляем существующий
                cursor.execute("""
                    UPDATE user_profile 
                    SET birth_year = %s,
                        gender = %s,
                        height = %s,
                        initial_weight = %s,
                        target_weight = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = %s
                    RETURNING profile_id
                """, (profile_data.get('birth_year'), profile_data.get('gender'),
                    profile_data.get('height'), profile_data.get('initial_weight'), 
                    profile_data.get('target_weight'), user_id))
            else:
                # Вставляем новый
                cursor.execute("""
                    INSERT INTO user_profile (user_id, birth_year, gender, height, initial_weight, target_weight)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING profile_id
                """, (user_id, profile_data.get('birth_year'), profile_data.get('gender'),
                    profile_data.get('height'), profile_data.get('initial_weight'), 
                    profile_data.get('target_weight')))
            
            result = cursor.fetchone()
            if result:
                print(f"DEBUG: Профиль сохранен для user_id={user_id}")
            return result

    def get_user_profile(self, user_id):
        """Получение профиля пользователя"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM user_profile WHERE user_id = %s", (user_id,))
            return cursor.fetchone()
    def add_habit_from_list(self, user_id, habit_name):
        """Добавление привычки из предустановленного списка (с проверкой на дубликат)"""
        habits_list = self.get_all_habits()
        habit = next((h for h in habits_list if h['name'] == habit_name), None)
        
        if not habit:
            return None
        
        with self.get_cursor(commit=True) as cursor:
            # Сначала получаем правильный user_id
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            
            if not user_record:
                print(f"Ошибка: пользователь с id={user_id} не найден")
                return None
            
            real_user_id = user_record['user_id']
            
            # ПРОВЕРКА: существует ли уже такая привычка у пользователя
            cursor.execute("""
                SELECT habit_id FROM habits 
                WHERE user_id = %s AND habit_name = %s AND is_active = TRUE
            """, (real_user_id, habit_name))
            
            existing = cursor.fetchone()
            if existing:
                print(f"Привычка '{habit_name}' уже существует у пользователя {real_user_id}")
                return 'duplicate'  # Специальное значение для дубликата
            
            # Добавляем новую привычку
            cursor.execute("""
                INSERT INTO habits (user_id, habit_name, habit_type, target_value, unit)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING habit_id
            """, (real_user_id, habit['name'], habit['type'], habit['target'], habit['unit']))
            habit_id = cursor.fetchone()['habit_id']
            
            cursor.execute("""
                INSERT INTO streaks (habit_id, current_streak, longest_streak)
                VALUES (%s, 0, 0)
            """, (habit_id,))
            
            return habit_id
        
    def log_habit_completion(self, habit_id, log_date, actual_value=None, is_completed=True):
        """Фиксация выполнения привычки"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("""
                INSERT INTO habit_logs (habit_id, log_date, actual_value, is_completed)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (habit_id, log_date) 
                DO UPDATE SET actual_value = EXCLUDED.actual_value,
                              is_completed = EXCLUDED.is_completed
                RETURNING log_id
            """, (habit_id, log_date, actual_value, is_completed))
            
            result = cursor.fetchone()
            self._update_streak(cursor, habit_id, log_date, is_completed)
            return result
    
    def _update_streak(self, cursor, habit_id, log_date, is_completed):
        """Обновление стрика привычки"""
        if is_completed:
            cursor.execute("SELECT current_streak, longest_streak FROM streaks WHERE habit_id = %s", (habit_id,))
            streak = cursor.fetchone()
            
            if not streak:
                cursor.execute("""
                    INSERT INTO streaks (habit_id, current_streak, longest_streak, last_completed_date)
                    VALUES (%s, 1, 1, %s)
                """, (habit_id, log_date))
                return
            
            previous_date = log_date - timedelta(days=1)
            cursor.execute("""
                SELECT is_completed FROM habit_logs 
                WHERE habit_id = %s AND log_date = %s
            """, (habit_id, previous_date))
            previous_log = cursor.fetchone()
            
            if previous_log and previous_log['is_completed']:
                cursor.execute("""
                    UPDATE streaks
                    SET current_streak = current_streak + 1,
                        longest_streak = GREATEST(longest_streak, current_streak + 1),
                        last_completed_date = %s
                    WHERE habit_id = %s
                """, (log_date, habit_id))
            else:
                cursor.execute("""
                    UPDATE streaks
                    SET current_streak = 1,
                        longest_streak = GREATEST(longest_streak, 1),
                        last_completed_date = %s
                    WHERE habit_id = %s
                """, (log_date, habit_id))
        else:
            cursor.execute("""
                UPDATE streaks
                SET current_streak = 0
                WHERE habit_id = %s
            """, (habit_id,))
    
    def get_habit_stats(self, habit_id, days=30):
        """Получение статистики по привычке за период"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                SELECT 
                    h.habit_name,
                    h.target_value,
                    h.unit,
                    COALESCE(s.current_streak, 0) as current_streak,
                    COALESCE(s.longest_streak, 0) as longest_streak,
                    COUNT(CASE WHEN hl.is_completed THEN 1 END) as completed_days,
                    %s as total_days_period
                FROM habits h
                LEFT JOIN streaks s ON h.habit_id = s.habit_id
                LEFT JOIN habit_logs hl ON h.habit_id = hl.habit_id 
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '%s days'
                WHERE h.habit_id = %s
                GROUP BY h.habit_id, s.current_streak, s.longest_streak, h.habit_name, h.target_value, h.unit
            """, (days, days, habit_id))
            result = cursor.fetchone()
            
            if not result:
                return {
                    'habit_name': 'Привычка',
                    'target_value': None,
                    'unit': None,
                    'current_streak': 0,
                    'longest_streak': 0,
                    'completed_days': 0,
                    'total_days_period': days
                }
            return result
    
    def get_user_habits(self, user_id, active_only=True):
        """Получение списка привычек пользователя"""
        with self.get_cursor() as cursor:
            # Сначала получаем правильный user_id
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            
            if not user_record:
                return []
            
            real_user_id = user_record['user_id']
            
            query = """
                SELECT h.*, 
                    s.current_streak, 
                    s.longest_streak,
                    EXISTS(
                        SELECT 1 FROM habit_logs 
                        WHERE habit_id = h.habit_id 
                        AND log_date = CURRENT_DATE
                    ) as completed_today
                FROM habits h
                LEFT JOIN streaks s ON h.habit_id = s.habit_id
                WHERE h.user_id = %s
            """
            if active_only:
                query += " AND h.is_active = TRUE"
            query += " ORDER BY h.created_at DESC"
            
            cursor.execute(query, (real_user_id,))
            return cursor.fetchall()

    def deactivate_habit(self, user_id, habit_id):
        """Мягкое удаление привычки пользователя (is_active = FALSE)"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                return None

            real_user_id = user_record['user_id']

            cursor.execute("""
                UPDATE habits
                SET is_active = FALSE
                WHERE habit_id = %s
                    AND user_id = %s
                    AND is_active = TRUE
                RETURNING habit_name
            """, (habit_id, real_user_id))

            result = cursor.fetchone()
            return result['habit_name'] if result else None
    
    def get_weekly_report_data(self, user_id):
        """Получение данных для недельного отчета"""
        with self.get_cursor() as cursor:
            # Сначала получаем реальный user_id
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            
            if not user_record:
                return []
            
            real_user_id = user_record['user_id']
            
            # Получаем все активные привычки и их логи за 7 дней
            cursor.execute("""
                SELECT 
                    h.habit_name,
                    h.habit_type,
                    DATE(hl.log_date) as date,
                    hl.is_completed,
                    hl.actual_value,
                    h.target_value,
                    h.created_at
                FROM habits h
                LEFT JOIN habit_logs hl ON h.habit_id = hl.habit_id
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '7 days'
                WHERE h.user_id = %s AND h.is_active = TRUE
                ORDER BY h.habit_name, hl.log_date
            """, (real_user_id,))
            
            result = cursor.fetchall()
            print(f"DEBUG: get_weekly_report_data вернул {len(result)} строк")
            return result
    
    def check_and_reset_streaks(self):
        """Проверка и сброс стриков для пропущенных дней"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("""
                SELECT h.habit_id, s.current_streak, s.last_completed_date
                FROM habits h
                JOIN streaks s ON h.habit_id = s.habit_id
                WHERE h.is_active = TRUE
            """)
            habits = cursor.fetchall()
            
            today = date.today()
            
            for habit in habits:
                last_date = habit['last_completed_date']
                if not last_date:
                    continue
                
                days_passed = (today - last_date).days
                if days_passed > 1 and habit['current_streak'] > 0:
                    cursor.execute("""
                        UPDATE streaks SET current_streak = 0 WHERE habit_id = %s
                    """, (habit['habit_id'],))
                    print(f"Стрик сброшен для привычки {habit['habit_id']}")
    
    def add_health_metrics(self, user_id, metric_date, metrics):
        """Добавление медицинских показателей"""
        with self.get_cursor(commit=True) as cursor:
            cursor.execute("""
                INSERT INTO health_metrics 
                (user_id, metric_date, systolic, diastolic, weight, mood_score, energy_score, sleep_quality, stress_level, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, metric_date) 
                DO UPDATE SET
                    systolic = EXCLUDED.systolic,
                    diastolic = EXCLUDED.diastolic,
                    weight = EXCLUDED.weight,
                    mood_score = EXCLUDED.mood_score,
                    energy_score = EXCLUDED.energy_score,
                    sleep_quality = EXCLUDED.sleep_quality,
                    stress_level = EXCLUDED.stress_level,
                    notes = EXCLUDED.notes
                RETURNING metric_id
            """, (
                user_id, metric_date,
                metrics.get('systolic'), metrics.get('diastolic'),
                metrics.get('weight'), metrics.get('mood_score'),
                metrics.get('energy_score'), metrics.get('sleep_quality'),
                metrics.get('stress_level'), metrics.get('notes')
            ))
            return cursor.fetchone()
    
    def get_health_metrics(self, user_id, days=30):
        """Получение медицинских показателей за период"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                SELECT * FROM health_metrics
                WHERE user_id = %s 
                    AND metric_date >= CURRENT_DATE - INTERVAL '%s days'
                ORDER BY metric_date DESC
            """, (user_id, days))
            return cursor.fetchall()
    
    def close(self):
        """Закрытие соединения с БД"""
        if self.conn:
            self.conn.close()
            logger.info("Database connection closed")