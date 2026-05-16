import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
import threading
import time
from datetime import datetime, date, timedelta
import logging
import os
import json
import re

from config import VK_TOKEN, GROUP_ID, API_VERSION
from database import Database
from analytics import Analytics

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class HabitBot:
    def __init__(self):
        self.vk_session = vk_api.VkApi(token=VK_TOKEN, api_version=API_VERSION)
        self.vk = self.vk_session.get_api()
        self.longpoll = VkBotLongPoll(self.vk_session, GROUP_ID)
        self.db = Database()
        self.db.connect()
        self.analytics = Analytics(self.db)
        self.user_states = {}
    
    def send_message(self, user_id, message, keyboard=None, attachment=None):
        """Отправка сообщения пользователю"""
        try:
            params = {'user_id': user_id, 'message': message, 'random_id': 0}
            if keyboard:
                params['keyboard'] = keyboard.get_keyboard()
            if attachment:
                params['attachment'] = attachment
            self.vk.messages.send(**params)
            return True
        except Exception as e:
            print(f"Ошибка отправки: {e}")
            return False
    
    def format_days(self, days):
        """Правильное склонение слова 'день'"""
        if days % 10 == 1 and days % 100 != 11:
            return f"{days} день"
        elif 2 <= days % 10 <= 4 and (days % 100 < 10 or days % 100 >= 20):
            return f"{days} дня"
        else:
            return f"{days} дней"
    
    def get_main_keyboard(self):
        """Главная клавиатура"""
        keyboard = VkKeyboard(one_time=False)
        keyboard.add_button('➕ Новая привычка', color=VkKeyboardColor.PRIMARY)
        keyboard.add_button('📊 Мои привычки', color=VkKeyboardColor.SECONDARY)
        keyboard.add_line()
        keyboard.add_button('✅ Отметить выполнение', color=VkKeyboardColor.POSITIVE)
        keyboard.add_button('📈 Статистика', color=VkKeyboardColor.SECONDARY)
        keyboard.add_line()
        keyboard.add_button('📅 Недельный отчет', color=VkKeyboardColor.PRIMARY)
        keyboard.add_button('🧠 Аналитика', color=VkKeyboardColor.PRIMARY)
        keyboard.add_line()
        keyboard.add_button('🩺 Здоровье', color=VkKeyboardColor.PRIMARY)
        keyboard.add_button('👤 Мой профиль', color=VkKeyboardColor.SECONDARY)
        return keyboard
    
    def streak_checker(self):
        """Фоновый поток для проверки стриков раз в день"""
        while True:
            now = datetime.now()
            midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            seconds_until_midnight = (midnight - now).total_seconds()
            time.sleep(seconds_until_midnight)
            self.db.check_and_reset_streaks()
            print("Ежедневная проверка стриков выполнена")
    
    def handle_message(self, event):
        """Обработка входящих сообщений"""
        user_id = event.obj.message['from_id']
        text = event.obj.message['text']
        payload_raw = event.obj.message.get('payload')
        
        print(f"🔍 DEBUG: Новое сообщение от {user_id}: '{text}'")
        
        # Регистрируем пользователя, если его нет
        user = self.db.get_user(user_id)
        print(f"🔍 DEBUG: Пользователь найден в БД: {user is not None}")
        
        if not user:
            print("🔍 DEBUG: Регистрируем нового пользователя...")
            try:
                user_info = self.vk.users.get(user_ids=user_id)[0]
                result = self.db.register_user(user_id, user_id, user_info['first_name'], user_info['last_name'])
                print(f"🔍 DEBUG: Результат регистрации: {result}")
                
                self.send_message(user_id, 
                    f"👋 Привет, {user_info['first_name']}!\n\n"
                    "Я бот для отслеживания полезных привычек!\n\n"
                    "✅ Выберите привычки из списка\n"
                    "💊 Отслеживайте здоровье\n"
                    "📊 Получайте персональную аналитику\n\n"
                    "📝 Хотите заполнить профиль (возраст, рост, вес)?\n"
                    "Это поможет боту давать персональные рекомендации.\n\n"
                    "👉 Нажмите '👤 Мой профиль' в меню или продолжите без профиля.",
                    self.get_main_keyboard())
                return
            except Exception as e:
                print(f"Ошибка регистрации: {e}")
                self.send_message(user_id, "Произошла ошибка при регистрации. Попробуйте позже.")
                return
        
        # Обработка payload (нажатий на кнопки)
        if payload_raw:
            try:
                payload = json.loads(payload_raw)
                action = payload.get('action')
                print(f"🔍 DEBUG: Payload action={action}")
                
                if action == 'check':
                    self.check_habit(user_id, payload.get('habit_id'))
                    return
                elif action == 'stat':
                    self.show_habit_statistics(user_id, payload.get('habit_id'))
                    return
                elif action == 'select_habit':
                    self.add_selected_habit(user_id, payload.get('habit_name'))
                    return
            except json.JSONDecodeError as e:
                print(f"Ошибка парсинга payload: {e}")
        
        # Обработка команд из меню здоровья
        if text == '📝 Ввести показатели':
            self.enter_blood_pressure(user_id)
            return
        elif text == '📊 История':
            self.show_health_history(user_id)
            return
        elif text == '🩸 Давление':
            self.enter_blood_pressure(user_id)
            return
        elif text == '⚡ Энергия':
            self.enter_energy(user_id)
            return
        elif text == '⚖️ Вес':
            self.enter_weight(user_id)
            return
        elif text == '📊 Стресс':
            self.enter_stress(user_id)
            return
        
        # Обработка текстовых команд
        print(f"🔍 DEBUG: Обработка текстовой команды: '{text}'")
        
        if text == '➕ Новая привычка':
            self.show_habits_list(user_id)
        elif text == '📊 Мои привычки':
            self.show_habits(user_id)
        elif text == '✅ Отметить выполнение':
            self.show_habits_for_check(user_id)
        elif text == '📈 Статистика':
            self.show_statistics_menu(user_id)
        elif text == '📅 Недельный отчет':
            self.send_weekly_report(user_id)
        elif text == '🧠 Аналитика':
            self.send_personal_analytics(user_id)
        elif text == '🩺 Здоровье':
            self.health_menu(user_id)
        elif text == '👤 Мой профиль':
            self.profile_menu(user_id)
        elif text == '📝 Заполнить профиль':
            self.start_profile_setup(user_id)
        elif text == '✏️ Редактировать профиль':
            self.start_profile_setup(user_id)
        elif text == '🔙 Назад':
            if user_id in self.user_states:
                self.handle_back_button(user_id)
            else:
                self.send_message(user_id, "Главное меню:", self.get_main_keyboard())
        elif text.strip().lower() == 'удалить':
            state = self.user_states.get(user_id, {}).get('state')
            if state == 'viewing_habits_list':
                self.prompt_delete_habit_number(user_id)
            else:
                self.send_message(
                    user_id,
                    "Чтобы удалить привычку, сначала откройте раздел '📊 Мои привычки'.",
                    self.get_main_keyboard()
                )
        elif user_id in self.user_states:
            state = self.user_states[user_id].get('state')
            print(f"🔍 DEBUG: Пользователь в состоянии: {state}")
            
            if state == 'waiting_habit_number':
                self.add_habit_by_number(user_id, text)
            elif state == 'waiting_delete_habit_number':
                self.delete_habit_by_number(user_id, text)
            elif state == 'profile_setup':
                self.process_profile_setup(user_id, text)
            elif state == 'health_menu':
                self.health_menu(user_id)
            elif state == 'entering_bp':
                self.save_blood_pressure(user_id, text)
            elif state == 'entering_energy':
                self.save_energy(user_id, text)
            elif state == 'entering_weight':
                self.save_weight(user_id, text)
            elif state == 'entering_stress':
                self.save_stress(user_id, text)
            else:
                self.user_states.pop(user_id, None)
                self.send_message(user_id, "Главное меню:", self.get_main_keyboard())
        else:
            self.send_message(user_id, 
                "Используйте кнопки меню для управления привычками:\n\n"
                "➕ Новая привычка - добавить привычку из списка\n"
                "📊 Мои привычки - посмотреть список\n"
                "✅ Отметить выполнение - отметить выполненную привычку\n"
                "📈 Статистика - посмотреть прогресс\n"
                "📅 Недельный отчет - получить отчет\n"
                "🧠 Аналитика - персональные инсайты\n"
                "🤖 ИИ анализ - рекомендации от искусственного интеллекта\n"
                "🩺 Здоровье - медицинские показатели\n"
                "👤 Мой профиль - возраст, рост, вес",
                self.get_main_keyboard())
    
    # ========== РАБОТА С ПРИВЫЧКАМИ ==========
     
    def show_habits_list(self, user_id):
        """Показ списка доступных привычек с номерами"""
        habits = self.db.get_all_habits()
        
        message = "📋 Доступные привычки:\n\n"
        for i, habit in enumerate(habits, 1):
            message += f"{i}. {habit['emoji']} {habit['name']}\n"
        
        message += "\n✏️ Введите номер привычки, которую хотите добавить\n"
        message += "Или нажмите '🔙 Назад' для возврата в главное меню."
        
        self.user_states[user_id] = {
            'state': 'waiting_habit_number',
            'habits_list': habits
        }
        
        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, message, keyboard)
    
    def add_habit_by_number(self, user_id, number_text):
        """Добавление привычки по номеру из списка с проверкой на дубликат"""
        try:
            number = int(number_text)
            state_data = self.user_states.get(user_id, {})
            habits = state_data.get('habits_list', [])
            
            if 1 <= number <= len(habits):
                selected_habit = habits[number - 1]
                habit_name = selected_habit['name']
                
                with self.db.get_cursor() as cursor:
                    cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                    user_record = cursor.fetchone()
                    if not user_record:
                        self.send_message(user_id, "❌ Ошибка: пользователь не найден.", self.get_main_keyboard())
                        return
                    real_user_id = user_record['user_id']
                
                result = self.db.add_habit_from_list(real_user_id, habit_name)
                
                if result == 'duplicate':
                    self.user_states.pop(user_id, None)
                    self.send_message(user_id, f"⚠️ Привычка '{habit_name}' уже есть в вашем списке!", self.get_main_keyboard())
                elif result:
                    self.user_states.pop(user_id, None)
                    self.send_message(user_id, f"✅ Привычка '{habit_name}' успешно добавлена!\n\nНе забывайте отмечать выполнение каждый день.", self.get_main_keyboard())
                else:
                    self.send_message(user_id, "❌ Ошибка при добавлении привычки", self.get_main_keyboard())
            else:
                self.send_message(user_id, f"❌ Неверный номер. Введите число от 1 до {len(habits)}.", 
                                VkKeyboard(one_time=True).add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY))
        except ValueError:
            self.send_message(user_id, "❌ Пожалуйста, введите номер привычки (цифру).", 
                            VkKeyboard(one_time=True).add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY))
    
    def add_selected_habit(self, user_id, habit_name):
        """Добавление выбранной привычки с проверкой на дубликат"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "❌ Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        result = self.db.add_habit_from_list(real_user_id, habit_name)
        
        if result == 'duplicate':
            self.send_message(user_id, f"⚠️ Привычка '{habit_name}' уже есть в вашем списке!", self.get_main_keyboard())
        elif result:
            self.send_message(user_id, f"✅ Привычка '{habit_name}' успешно добавлена!", self.get_main_keyboard())
        else:
            self.send_message(user_id, "❌ Ошибка при добавлении привычки", self.get_main_keyboard())
        
    def show_habits(self, user_id):
        """Показ списка привычек пользователя"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        habits = self.db.get_user_habits(real_user_id)
        if not habits:
            self.send_message(user_id, "У вас пока нет привычек. Нажмите '➕ Новая привычка' чтобы добавить.", self.get_main_keyboard())
            return
        
        message = "📋 Ваши привычки:\n\n"
        for i, habit in enumerate(habits, 1):
            status = "✅" if habit['completed_today'] else "⭕"
            streak = f"🔥 Стрик: {self.format_days(habit['current_streak'])}" if habit['current_streak'] > 0 else ""
            message += f"{status} {i}. {habit['habit_name']}\n"
            if streak:
                message += f"   {streak}\n"
            message += "\n"
        message += "Введите слово 'Удалить', если хотите удалить привычку.\n"
        message += "Или нажмите '🔙 Назад' для возврата в главное меню."

        self.user_states[user_id] = {
            'state': 'viewing_habits_list',
            'habits_list': habits
        }

        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, message, keyboard)

    def prompt_delete_habit_number(self, user_id):
        """Запрос номера привычки для удаления"""
        state_data = self.user_states.get(user_id, {})
        habits = state_data.get('habits_list', [])

        if not habits:
            self.user_states.pop(user_id, None)
            self.send_message(user_id, "У вас пока нет привычек для удаления.", self.get_main_keyboard())
            return

        self.user_states[user_id] = {
            'state': 'waiting_delete_habit_number',
            'habits_list': habits
        }

        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, "Введите номер привычки, которую хотите удалить:", keyboard)

    def delete_habit_by_number(self, user_id, number_text):
        """Удаление привычки по номеру из списка"""
        state_data = self.user_states.get(user_id, {})
        habits = state_data.get('habits_list', [])

        try:
            number = int(number_text)
            if not (1 <= number <= len(habits)):
                self.send_message(
                    user_id,
                    f"❌ Неверный номер. Введите число от 1 до {len(habits)}.",
                    self.get_main_keyboard()
                )
                return

            selected_habit = habits[number - 1]
            habit_name = self.db.deactivate_habit(user_id, selected_habit['habit_id'])

            if habit_name:
                self.user_states.pop(user_id, None)
                self.send_message(
                    user_id,
                    f"🗑️ Привычка '{habit_name}' удалена из вашего списка.",
                    self.get_main_keyboard()
                )
            else:
                self.send_message(
                    user_id,
                    "❌ Не удалось удалить привычку. Попробуйте снова.",
                    self.get_main_keyboard()
                )
        except ValueError:
            self.send_message(
                user_id,
                "❌ Пожалуйста, введите номер привычки (цифру).",
                self.get_main_keyboard()
            )
    
    def show_habits_for_check(self, user_id):
        """Показ привычек для отметки выполнения"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        habits = self.db.get_user_habits(real_user_id)
        if not habits:
            self.send_message(user_id, "У вас пока нет привычек.", self.get_main_keyboard())
            return
        
        keyboard = VkKeyboard(one_time=True)
        has_uncompleted = False
        emoji_map = {'activity': '🏃‍♂️', 'water': '💧', 'sleep': '😴', 'mental': '🧠', 'nutrition': '🥗', 'avoid': '🚫', 'medical': '💊'}
        
        for habit in habits:
            if not habit['completed_today']:
                emoji = emoji_map.get(habit['habit_type'], '✅')
                button_text = f"{emoji} {habit['habit_name']}"
                payload = json.dumps({"action": "check", "habit_id": habit['habit_id']})
                keyboard.add_button(button_text, color=VkKeyboardColor.POSITIVE, payload=payload)
                keyboard.add_line()
                has_uncompleted = True
        
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        
        if not has_uncompleted:
            self.send_message(user_id, "✅ Все привычки на сегодня уже выполнены!", self.get_main_keyboard())
            return
        
        message = "✅ Отметьте выполненные привычки:\n\n"
        for habit in habits:
            status = "✅" if habit['completed_today'] else "❌"
            emoji = emoji_map.get(habit['habit_type'], '📌')
            message += f"{status} {emoji} {habit['habit_name']}\n"
        
        self.send_message(user_id, message, keyboard)
    
    def check_habit(self, user_id, habit_id):
        """Отметка выполнения привычки"""
        today = date.today()
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT * FROM habits WHERE habit_id = %s", (habit_id,))
                habit = cursor.fetchone()
            
            if not habit:
                self.send_message(user_id, "Привычка не найдена.", self.get_main_keyboard())
                return
            
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT is_completed FROM habit_logs WHERE habit_id = %s AND log_date = %s", (habit_id, today))
                already_completed = cursor.fetchone()
            
            if already_completed and already_completed['is_completed']:
                self.send_message(user_id, f"⚠️ Привычка уже отмечена сегодня!", self.get_main_keyboard())
                return
            
            self.db.log_habit_completion(habit_id, today, is_completed=True)
            
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT current_streak FROM streaks WHERE habit_id = %s", (habit_id,))
                streak_info = cursor.fetchone()
                current_streak = streak_info['current_streak'] if streak_info else 0
            Привет
            streak_text = self.format_days(current_streak)
            message = f"✅ Отлично! Привычка '{habit['habit_name']}' отмечена!\n"
            if current_streak > 0:
                message += f"🔥 Ваш стрик: {streak_text}!\n"
            message += "Продолжайте в том же духе! 💪"
            self.send_message(user_id, message, self.get_main_keyboard())
        except Exception as e:
            print(f"Ошибка отметки: {e}")
            self.send_message(user_id, "Произошла ошибка. Попробуйте позже.", self.get_main_keyboard())
    
    # ========== СТАТИСТИКА ==========
    def send_deep_analytics(self, user_id):
        """Отправка глубокой статистической аналитики"""
        self.send_message(user_id, "📊 Провожу глубокий анализ ваших привычек...", self.get_main_keyboard())
        
        # Получаем статистический анализ
        insights = self.analytics.perform_statistical_analysis(user_id)
        
        if isinstance(insights, str):
            # Если вернулась ошибка
            self.send_message(user_id, insights, self.get_main_keyboard())
            return
        
        if not insights:
            self.send_message(user_id, "Недостаточно данных для глубокого анализа. Продолжайте отмечать привычки!", self.get_main_keyboard())
            return
        
        # Формируем красивый отчёт
        report = "🧠 ГЛУБОКИЙ АНАЛИЗ ПРИВЫЧЕК\n\n"
        report += "📊 Статистический анализ ваших данных за последние 30 дней:\n\n"
        
        for insight in insights[:10]:  # показываем топ-10 инсайтов
            report += f"• {insight}\n\n"
        
        report += "═" * 25 + "\n"
        report += "💡 *Чем больше данных, тем точнее анализ!*"
        
        self.send_message(user_id, report, self.get_main_keyboard())
    def show_statistics_menu(self, user_id):
        """Показ меню статистики"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        habits = self.db.get_user_habits(real_user_id)
        if not habits:
            self.send_message(user_id, "У вас пока нет привычек.", self.get_main_keyboard())
            return
        
        # Сохраняем состояние для кнопки "Назад"
        self.user_states[user_id] = {'state': 'statistics_menu'}
        
        keyboard = VkKeyboard(one_time=True)
        emoji_map = {'activity': '🏃‍♂️', 'water': '💧', 'sleep': '😴', 'mental': '🧠', 'nutrition': '🥗', 'avoid': '🚫', 'medical': '💊'}
        
        for habit in habits:
            emoji = emoji_map.get(habit['habit_type'], '📊')
            button_text = f"{emoji} {habit['habit_name']}"
            payload = json.dumps({"action": "stat", "habit_id": habit['habit_id']})
            keyboard.add_button(button_text, color=VkKeyboardColor.SECONDARY, payload=payload)
            keyboard.add_line()
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        
        self.send_message(user_id, "📈 Выберите привычку для просмотра статистики:", keyboard)
    
    def show_habit_statistics(self, user_id, habit_id):
        """Показ статистики по привычке с эмодзи-календарем"""
        stats = self.db.get_habit_stats(habit_id)
        if not stats:
            self.send_message(user_id, "Статистика не найдена.")
            return
        
        # Сохраняем состояние для кнопки "Назад"
        self.user_states[user_id] = {'state': 'viewing_statistics'}
        
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT habit_type FROM habits WHERE habit_id = %s", (habit_id,))
            habit_info = cursor.fetchone()
            habit_type = habit_info['habit_type'] if habit_info else 'custom'
        
        emoji_map = {'water': '💧', 'sleep': '😴', 'self_care': '🧴', 'custom': '📝'}
        emoji = emoji_map.get(habit_type, '📊')
        
        current_streak_text = self.format_days(stats['current_streak'])
        longest_streak_text = self.format_days(stats['longest_streak'])
        
        message = f"{emoji} Статистика: {stats['habit_name']}\n\n"
        message += f"📈 Текущий стрик: {current_streak_text}\n"
        message += f"🏆 Рекордный стрик: {longest_streak_text}\n"
        
        if stats['target_value']:
            message += f"🎯 Цель: {stats['target_value']} {stats['unit']}\n"
        
        message += "\n" + "─" * 25 + "\n"
        
        calendar_message = self.analytics.generate_calendar(habit_id)
        if calendar_message:
            message += calendar_message
        
        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, message, keyboard)
    
    # ========== ОТЧЕТЫ И АНАЛИТИКА ==========
    
    def send_weekly_report(self, user_id):
        """Отправка недельного отчета"""
        self.send_message(user_id, "📊 Генерирую недельный отчет...", self.get_main_keyboard())
        try:
            text_report = self.analytics.generate_weekly_report(user_id)
            self.send_message(user_id, text_report, self.get_main_keyboard())
        except Exception as e:
            print(f"Ошибка отчета: {e}")
            self.send_message(user_id, "Ошибка формирования отчета.", self.get_main_keyboard())
    
    def send_personal_analytics(self, user_id):
        """Отправка персональной аналитики"""
        self.send_message(user_id, "🧠 Анализирую ваши привычки...", self.get_main_keyboard())
        try:
            # 1. Корреляционный анализ
            report = ""
            
            # 2. Количественный анализ (вода/сон)
            quantity_insights = self.analytics.analyze_quantity_correlations(user_id)
            if quantity_insights:
                report += "\n" + "═" * 25 + "\n\n📊 Детальный анализ:\n\n"
                for insight in quantity_insights:
                    report += f"{insight}\n"
            
            # 3. ГЛУБОКИЙ СТАТИСТИЧЕСКИЙ АНАЛИЗ — ДОБАВЬТЕ ЭТОТ БЛОК
            deep_insights = self.analytics.perform_statistical_analysis(user_id)
            
            if deep_insights and isinstance(deep_insights, list) and deep_insights:
                report += "\n" + "═" * 25 + "\n\n📊 ГЛУБОКИЙ СТАТИСТИЧЕСКИЙ АНАЛИЗ:\n\n"
                for insight in deep_insights[:8]:
                    report += f"• {insight}\n"
            elif isinstance(deep_insights, str):
                report += "\n" + "═" * 25 + f"\n\n{deep_insights}"
            
            self.send_message(user_id, report, self.get_main_keyboard())
            
        except Exception as e:
            print(f"Ошибка аналитики: {e}")
            import traceback
            traceback.print_exc()
            self.send_message(user_id, "Ошибка анализа. Попробуйте позже.", self.get_main_keyboard())
    # ========== МЕДИЦИНСКИЕ ПОКАЗАТЕЛИ ==========
    
    def health_menu(self, user_id):
        """Меню здоровья с выбором показателей"""
        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🩸 Давление', color=VkKeyboardColor.PRIMARY)
        keyboard.add_button('⚡ Энергия', color=VkKeyboardColor.SECONDARY)
        keyboard.add_line()
        keyboard.add_button('⚖️ Вес', color=VkKeyboardColor.SECONDARY)
        keyboard.add_button('📊 Стресс', color=VkKeyboardColor.SECONDARY)
        keyboard.add_line()
        keyboard.add_button('📊 История', color=VkKeyboardColor.SECONDARY)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        
        self.send_message(user_id, "🩺 Медицинские показатели\n\nВыберите, что хотите отметить:", keyboard)
    
    def enter_blood_pressure(self, user_id):
        """Ввод давления"""
        self.user_states[user_id] = {'state': 'entering_bp'}
        self.send_message(user_id, "🩸 Введите давление:\n\nФормат: `120/80` или `120 80`\n\nгде:\n• 120 - верхнее давление\n• 80 - нижнее давление\n\nИли нажмите '🔙 Назад' для отмены.",
                         VkKeyboard(one_time=True).add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY))
    
    def save_blood_pressure(self, user_id, text):
        """Сохранение давления"""
        try:
            if '/' in text:
                parts = text.split('/')
            else:
                parts = text.split()
            if len(parts) >= 2:
                systolic = int(parts[0])
                diastolic = int(parts[1])
                
                with self.db.get_cursor() as cursor:
                    cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                    user_record = cursor.fetchone()
                    if not user_record:
                        self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                        return
                    real_user_id = user_record['user_id']
                
                self.db.add_health_metrics(real_user_id, date.today(), {'systolic': systolic, 'diastolic': diastolic})
                self.user_states.pop(user_id, None)
                self.send_message(user_id, f"✅ Давление {systolic}/{diastolic} сохранено!", self.get_main_keyboard())
            else:
                raise ValueError
        except Exception as e:
            print(f"Ошибка: {e}")
            self.send_message(user_id, "❌ Неверный формат. Используйте: 120/80", self.get_main_keyboard())
    
    def enter_energy(self, user_id):
        """Ввод уровня энергии"""
        self.user_states[user_id] = {'state': 'entering_energy'}
        keyboard = VkKeyboard(one_time=True)
        for i in range(1, 11):
            if i <= 3:
                emoji = "🪫"
            elif i <= 6:
                emoji = "🔋"
            else:
                emoji = "⚡"
            keyboard.add_button(f"{emoji} {i}", color=VkKeyboardColor.SECONDARY)
            if i % 5 == 0:
                keyboard.add_line()
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, "⚡ Оцените уровень энергии:\n\n1 - нет сил | 10 - полон энергии\n\nВыберите цифру:", keyboard)
    
    def save_energy(self, user_id, text):
        """Сохранение уровня энергии"""
        try:
            numbers = re.findall(r'\d+', text)
            score = int(numbers[0]) if numbers else int(text)
            
            if 1 <= score <= 10:
                with self.db.get_cursor() as cursor:
                    cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                    user_record = cursor.fetchone()
                    if not user_record:
                        self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                        return
                    real_user_id = user_record['user_id']
                
                self.db.add_health_metrics(real_user_id, date.today(), {'energy_score': score})
                self.user_states.pop(user_id, None)
                self.send_message(user_id, f"⚡ Энергия: {score}/10 сохранена!", self.get_main_keyboard())
            else:
                raise ValueError
        except Exception as e:
            print(f"Ошибка: {e}")
            self.send_message(user_id, "❌ Введите число от 1 до 10.", self.get_main_keyboard())
    
    def enter_weight(self, user_id):
        """Ввод веса"""
        self.user_states[user_id] = {'state': 'entering_weight'}
        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, "⚖️ Введите вес:\n\nФормат: `70.5` (в кг)\n\nИли нажмите '🔙 Назад' для отмены.", keyboard)
    
    def save_weight(self, user_id, text):
        """Сохранение веса"""
        try:
            weight = float(text)
            
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                user_record = cursor.fetchone()
                if not user_record:
                    self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                    return
                real_user_id = user_record['user_id']
            
            self.db.add_health_metrics(real_user_id, date.today(), {'weight': weight})
            self.user_states.pop(user_id, None)
            self.send_message(user_id, f"⚖️ Вес: {weight} кг сохранен!", self.get_main_keyboard())
        except Exception as e:
            print(f"Ошибка: {e}")
            self.send_message(user_id, "❌ Неверный формат. Используйте: 70.5", self.get_main_keyboard())
    
    def enter_stress(self, user_id):
        """Ввод уровня стресса"""
        self.user_states[user_id] = {'state': 'entering_stress'}
        keyboard = VkKeyboard(one_time=True)
        for i in range(1, 11):
            if i <= 3:
                emoji = "😌"
            elif i <= 6:
                emoji = "😐"
            else:
                emoji = "😫"
            keyboard.add_button(f"{emoji} {i}", color=VkKeyboardColor.SECONDARY)
            if i % 5 == 0:
                keyboard.add_line()
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, "📊 Оцените уровень стресса:\n\n1 - нет стресса | 10 - максимальный стресс\n\nВыберите цифру:", keyboard)
    
    def save_stress(self, user_id, text):
        """Сохранение уровня стресса"""
        try:
            numbers = re.findall(r'\d+', text)
            score = int(numbers[0]) if numbers else int(text)
            
            if 1 <= score <= 10:
                with self.db.get_cursor() as cursor:
                    cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                    user_record = cursor.fetchone()
                    if not user_record:
                        self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                        return
                    real_user_id = user_record['user_id']
                
                self.db.add_health_metrics(real_user_id, date.today(), {'stress_level': score})
                self.user_states.pop(user_id, None)
                self.send_message(user_id, f"📊 Уровень стресса: {score}/10 сохранен!", self.get_main_keyboard())
            else:
                raise ValueError
        except Exception as e:
            print(f"Ошибка: {e}")
            self.send_message(user_id, "❌ Введите число от 1 до 10.", self.get_main_keyboard())
    
    def show_health_history(self, user_id):
        """Показ истории медицинских показателей"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        metrics = self.db.get_health_metrics(real_user_id, days=30)
        
        if not metrics:
            self.send_message(user_id, "📊 Пока нет данных. Нажмите '📝 Ввести показатели' чтобы добавить.", self.get_main_keyboard())
            return
        
        message = "🩺 История показателей (последние 7 записей)\n\n"
        for m in metrics[:7]:
            date_str = m['metric_date'].strftime('%d.%m')
            message += f"📅 {date_str}\n"
            if m.get('systolic'):
                message += f"   🩸 Давление: {m['systolic']}/{m['diastolic']}\n"
            if m.get('weight'):
                message += f"   ⚖️ Вес: {m['weight']} кг\n"
            if m.get('energy_score'):
                message += f"   ⚡ Энергия: {m['energy_score']}/10\n"
            if m.get('stress_level'):
                message += f"   📊 Стресс: {m['stress_level']}/10\n"
            message += "\n"
        
        # Клавиатура для возврата в меню здоровья
        keyboard = VkKeyboard(one_time=True)
        keyboard.add_button('📝 Ввести показатели', color=VkKeyboardColor.PRIMARY)
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        
        self.send_message(user_id, message, keyboard)
    
    # ========== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ==========
    
    def profile_menu(self, user_id):
        """Меню профиля пользователя"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                return
            real_user_id = user_record['user_id']
        
        profile = self.db.get_user_profile(real_user_id)
        
        keyboard = VkKeyboard(one_time=True)
        
        if profile:
            age = datetime.now().year - profile['birth_year']
            message = "👤 Ваш профиль\n\n"
            message += f"🎂 Возраст: {age} лет\n"
            message += f"🚻 Пол: {'Мужской' if profile['gender'] == 'M' else 'Женский'}\n"
            message += f"📏 Рост: {profile['height']} см\n"
            message += f"⚖️ Вес: {profile['initial_weight']} кг\n"
            if profile.get('target_weight'):
                message += f"🎯 Целевой вес: {profile['target_weight']} кг\n"
            
            # Расчет ИМТ — ИСПРАВЛЕНО
            try:
                height_m = float(profile['height']) / 100
                weight = float(profile['initial_weight'])
                bmi = weight / (height_m * height_m)
                message += f"\n📊 ИМТ: {bmi:.1f} - "
                if bmi < 18.5:
                    message += "недостаточный вес 📉"
                elif bmi < 25:
                    message += "нормальный вес ✅"
                elif bmi < 30:
                    message += "избыточный вес ⚠️"
                else:
                    message += "ожирение ⚠️⚠️⚠️"
            except Exception as e:
                print(f"Ошибка расчёта ИМТ: {e}")
                message += f"\n📊 ИМТ: не удалось рассчитать"
            
            keyboard.add_button('✏️ Редактировать профиль', color=VkKeyboardColor.PRIMARY)
        else:
            message = "👤 Профиль не заполнен\n\n"
            message += "Заполните профиль, чтобы получать:\n"
            message += "• Персональные нормы давления и пульса\n"
            message += "• Расчет и отслеживание ИМТ\n"
            message += "• Индивидуальные рекомендации\n\n"
            message += "Нажмите 'Заполнить профиль' чтобы начать."
            keyboard.add_button('📝 Заполнить профиль', color=VkKeyboardColor.PRIMARY)
        
        keyboard.add_line()
        keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
        self.send_message(user_id, message, keyboard)
    def start_profile_setup(self, user_id, step=0, profile_data=None):
        """Пошаговая настройка профиля"""
        if profile_data is None:
            profile_data = {}
        
        steps = [
            {"question": "🎂 Возраст\n\nСколько вам лет? (18-100):", "field": "age", "validator": lambda x: 18 <= int(x) <= 100},
            {"question": "🚻 Пол\n\nВыберите:\n1 - Мужской\n2 - Женский", "field": "gender", "validator": lambda x: x in ['1', '2', 'М', 'Ж', 'M', 'F']},
            {"question": "📏 Рост\n\nВаш рост в сантиметрах (100-220):", "field": "height", "validator": lambda x: 100 <= int(x) <= 220},
            {"question": "⚖️ Вес\n\nВаш текущий вес в килограммах (30-200):", "field": "weight", "validator": lambda x: 30 <= float(x) <= 200},
            {"question": "🎯 Целевой вес\n\nЦелевой вес (необязательно, введите 0 чтобы пропустить):", "field": "target", "validator": lambda x: float(x) >= 0}
        ]
        
        if step < len(steps):
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
                user_record = cursor.fetchone()
                if not user_record:
                    self.send_message(user_id, "Ошибка: пользователь не найден.", self.get_main_keyboard())
                    return
                real_user_id = user_record['user_id']
            
            self.user_states[user_id] = {
                'state': 'profile_setup',
                'step': step,
                'profile_data': profile_data,
                'steps': steps,
                'real_user_id': real_user_id
            }
            keyboard = VkKeyboard(one_time=True)
            keyboard.add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY)
            self.send_message(user_id, steps[step]["question"], keyboard)
        else:
            # Сохраняем профиль
            birth_year = datetime.now().year - profile_data['age']
            gender_map = {'1': 'M', '2': 'F', 'М': 'M', 'Ж': 'F', 'M': 'M', 'F': 'F'}
            gender = gender_map.get(str(profile_data['gender']), 'M')
            
            self.db.save_user_profile(profile_data['real_user_id'], {
                'birth_year': birth_year,
                'gender': gender,
                'height': profile_data['height'],
                'initial_weight': profile_data['weight'],
                'target_weight': profile_data['target'] if profile_data.get('target', 0) > 0 else None
            })
            self.user_states.pop(user_id, None)
            
            # Персональная рекомендация
            height_m = profile_data['height'] / 100
            bmi = profile_data['weight'] / (height_m * height_m)
            
            message = "✅ Профиль сохранен!\n\n"
            message += f"🎂 Возраст: {profile_data['age']} лет\n"
            message += f"🚻 Пол: {'Мужской' if gender == 'M' else 'Женский'}\n"
            message += f"📏 Рост: {profile_data['height']} см\n"
            message += f"⚖️ Вес: {profile_data['weight']} кг\n"
            if profile_data.get('target', 0) > 0:
                message += f"🎯 Целевой вес: {profile_data['target']} кг\n"
            
            message += f"\n📊 Ваш ИМТ: {bmi:.1f} - "
            if bmi < 18.5:
                message += "недостаточный вес. Рекомендуем набрать 5-10 кг."
            elif bmi < 25:
                message += "нормальный вес! Отлично, продолжайте в том же духе! ✅"
            elif bmi < 30:
                message += "избыточный вес. Рекомендуем сбросить 5-10 кг."
            else:
                message += "ожирение. Рекомендуем обратиться к врачу и начать программу снижения веса."
            
            self.send_message(user_id, message, self.get_main_keyboard())

    def process_profile_setup(self, user_id, text):
        """Обработка шагов настройки профиля"""
        state_data = self.user_states.get(user_id, {})
        step = state_data.get('step', 0)
        profile_data = state_data.get('profile_data', {})
        steps = state_data.get('steps', [])
        real_user_id = state_data.get('real_user_id')
        
        if step >= len(steps):
            return
        
        current_step = steps[step]
        
        try:
            if current_step['field'] == 'age':
                value = int(text)
                if not (18 <= value <= 100):
                    raise ValueError("Возраст должен быть от 18 до 100 лет")
                profile_data['age'] = value
                profile_data['real_user_id'] = real_user_id
            
            elif current_step['field'] == 'gender':
                if text not in ['1', '2', 'М', 'Ж', 'M', 'F']:
                    raise ValueError("Выберите 1 (Мужской) или 2 (Женский)")
                profile_data['gender'] = text
            
            elif current_step['field'] == 'height':
                value = int(text)
                if not (100 <= value <= 220):
                    raise ValueError("Рост должен быть от 100 до 220 см")
                profile_data['height'] = value
            
            elif current_step['field'] == 'weight':
                value = float(text)
                if not (30 <= value <= 200):
                    raise ValueError("Вес должен быть от 30 до 200 кг")
                profile_data['weight'] = value
            
            elif current_step['field'] == 'target':
                value = float(text)
                if value < 0:
                    raise ValueError("Вес не может быть отрицательным")
                profile_data['target'] = value if value > 0 else None
            
            self.start_profile_setup(user_id, step + 1, profile_data)
            
        except ValueError as e:
            self.send_message(user_id, f"❌ {e}\n\nПопробуйте еще раз:\n{current_step['question']}",
                            VkKeyboard(one_time=True).add_button('🔙 Назад', color=VkKeyboardColor.SECONDARY))
    def handle_back_button(self, user_id):
        """Обработка кнопки 'Назад' в разных состояниях"""
        state_data = self.user_states.get(user_id, {})
        current_state = state_data.get('state')
        
        back_states = [
            'waiting_habit_number',
            'viewing_habits_list',
            'waiting_delete_habit_number',
            'entering_bp',
            'entering_energy',
            'entering_weight',
            'entering_stress',
            'health_menu',
            'profile_setup'
        ]
        
        # Возврат из просмотра статистики одной привычки → в меню выбора привычек
        if current_state == 'viewing_statistics':
            self.show_statistics_menu(user_id)
            return
        # Возврат из меню выбора привычек для статистики → в главное меню
        elif current_state == 'statistics_menu':
            self.user_states.pop(user_id, None)
            self.send_message(user_id, "Главное меню:", self.get_main_keyboard())
            return
        elif current_state in back_states:
            self.user_states.pop(user_id, None)
            self.send_message(user_id, "Действие отменено.", self.get_main_keyboard())
        else:
            self.user_states.pop(user_id, None)
            self.send_message(user_id, "Главное меню:", self.get_main_keyboard())
    def run(self):
        """Запуск бота"""
        logger.info("Bot started")
        print("🚀 Бот запущен и готов к работе!")
        
        streak_thread = threading.Thread(target=self.streak_checker, daemon=True)
        streak_thread.start()
        print("Поток проверки стриков запущен")
        
        while True:
            try:
                for event in self.longpoll.listen():
                    if event.type == VkBotEventType.MESSAGE_NEW:
                        self.handle_message(event)
            except Exception as e:
                print(f"Ошибка в основном цикле: {e}")
                logger.error(f"Error in main loop: {e}")
                time.sleep(5)
if __name__ == '__main__':
    bot = HabitBot()
    bot.run()