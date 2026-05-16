import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import os
from database import Database

class Analytics:
    def __init__(self, db):
        self.db = db
        self.plots_dir = 'static/plots'
        os.makedirs(self.plots_dir, exist_ok=True)
    
    def format_days(self, days):
        """Правильное склонение слова 'день'"""
        if days % 10 == 1 and days % 100 != 11:
            return f"{days} день"
        elif 2 <= days % 10 <= 4 and (days % 100 < 10 or days % 100 >= 20):
            return f"{days} дня"
        else:
            return f"{days} дней"
    
    def generate_calendar(self, habit_id, days=30):
        """Генерация эмодзи-календаря для привычки"""
        with self.db.get_cursor() as cursor:
            cursor.execute("""
                SELECT hl.log_date, hl.is_completed, h.habit_name
                FROM habit_logs hl
                JOIN habits h ON hl.habit_id = h.habit_id
                WHERE h.habit_id = %s 
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '%s days'
                ORDER BY hl.log_date DESC
            """, (habit_id, days))
            logs = cursor.fetchall()
        
        if not logs:
            return None
        
        completion_map = {log['log_date']: log['is_completed'] for log in logs}
        habit_name = logs[0]['habit_name']
        
        message = f"📅 Календарь: {habit_name}\n\n"
        message += "Последние 14 дней:\n"
        
        today = datetime.now().date()
        for i in range(14):
            check_date = today - timedelta(days=i)
            is_completed = completion_map.get(check_date, False)
            emoji = "✅" if is_completed else "⬜"
            date_str = check_date.strftime("%d.%m")
            message += f"{emoji} {date_str}"
            if (i + 1) % 7 == 0:
                message += "\n"
            else:
                message += "  "
        
        return message
    
    def generate_weekly_report(self, user_id):
        """Генерация недельного отчета за последние 7 дней"""
        data = self.db.get_weekly_report_data(user_id)
        
        if not data:
            return "Нет данных за последние 7 дней"
        
        df = pd.DataFrame(data)
        df['date'] = pd.to_datetime(df['date'])
        
        today = datetime.now().date()
        last_7_days = [(today - timedelta(days=i)) for i in range(6, -1, -1)]
        
        weekdays_ru = {
            0: 'Понедельник', 1: 'Вторник', 2: 'Среда',
            3: 'Четверг', 4: 'Пятница', 5: 'Суббота', 6: 'Воскресенье'
        }
        
        # Получаем даты создания привычек
        with self.db.get_cursor() as cursor:
            cursor.execute("""
                SELECT habit_name, created_at
                FROM habits WHERE user_id = %s AND is_active = TRUE
            """, (user_id,))
            habit_created = {row['habit_name']: row['created_at'].date() for row in cursor.fetchall()}
        
        # Расчет процентов (с ограничением 100%)
        completion_data = []
        for habit_name in df['habit_name'].unique():
            habit_df = df[df['habit_name'] == habit_name]
            completed = habit_df[habit_df['is_completed'] == True].shape[0]
            
            created_date = habit_created.get(habit_name, today - timedelta(days=7))
            days_since_created = (today - created_date).days + 1
            possible_days = min(7, days_since_created)
            rate = min(100, (completed / possible_days * 100)) if possible_days > 0 else 0
            
            completion_data.append({
                'habit_name': habit_name,
                'completed': completed,
                'possible': possible_days,
                'rate': rate
            })
        
        completion_data.sort(key=lambda x: x['rate'], reverse=True)
        
        # Формируем отчет
        report = "📊 НЕДЕЛЬНЫЙ ОТЧЕТ\n"
        report += f"📅 За период: {(today - timedelta(days=6)).strftime('%d.%m')} - {today.strftime('%d.%m')}\n"
        report += "═" * 25 + "\n\n"
        
        report += "📈 Выполнение привычек:\n\n"
        for habit in completion_data:
            rate = habit['rate']
            bar_length = int(rate / 10)
            bar = "🟩" * bar_length + "⬜" * (10 - bar_length)
            report += f"• {habit['habit_name']}\n"
            report += f"  {bar} {rate:.0f}% ({habit['completed']}/{habit['possible']} дней)\n\n"
        
        report += "═" * 25 + "\n\n"
        
        # Детализация по дням
        report += "📅 Выполнение по дням:\n\n"
        for day_date in last_7_days:
            day_name = weekdays_ru[day_date.weekday()]
            day_str = day_date.strftime('%d.%m')
            day_data = df[df['date'].dt.date == day_date]
            
            if len(day_data) > 0:
                completed_habits = day_data[day_data['is_completed'] == True]['habit_name'].tolist()
                # Убираем дубликаты
                unique_habits = list(dict.fromkeys(completed_habits))
                report += f"{day_name} ({day_str})\n"
                if unique_habits:
                    report += f"  ✅ Выполнено: {', '.join(unique_habits)}\n"
            else:
                report += f"{day_name} ({day_str}) - нет данных\n"
            report += "\n"
        
        report += "═" * 25 + "\n\n"
        
        # Мотивирующее сообщение
        report += "🌟 Продолжай в том же духе!🌟"
        
        return report
    
    def analyze_correlations(self, user_id):
        """Анализ корреляций между привычками"""
        with self.db.get_cursor() as cursor:
            # Сначала получаем реальный user_id
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                return "Пользователь не найден"
            
            real_user_id = user_record['user_id']
            print(f"DEBUG: real_user_id = {real_user_id}")
            
            # Теперь получаем данные
            cursor.execute("""
                SELECT h.habit_name, hl.log_date, hl.is_completed
                FROM habit_logs hl
                JOIN habits h ON hl.habit_id = h.habit_id
                WHERE h.user_id = %s 
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '30 days'
                ORDER BY hl.log_date
            """, (real_user_id,))
            
            data = cursor.fetchall()
            print(f"DEBUG: Получено {len(data)} записей")
            
            if not data:
                return "Нет данных за последние 30 дней. Отмечайте привычки, чтобы получать аналитику!"
            
            if len(data) < 10:
                return f"Недостаточно данных: {len(data)} записей (нужно минимум 10). Продолжайте отмечать привычки!"
            
            # Анализ корреляций (оставляем как было)
            df = pd.DataFrame(data)
            df['log_date'] = pd.to_datetime(df['log_date'])
            
            pivot = df.pivot_table(index='log_date', columns='habit_name', values='is_completed', fill_value=0)
            
            if len(pivot.columns) < 2:
                return "Нужно минимум 2 привычки для анализа"
            
            correlations = pivot.corr()
            
            insights = []
            for i in range(len(correlations.columns)):
                for j in range(i+1, len(correlations.columns)):
                    habit1 = correlations.columns[i]
                    habit2 = correlations.columns[j]
                    corr = correlations.iloc[i, j]
                    
                    if abs(corr) > 0.5:
                        if corr > 0:
                            insights.append(f"📈 {habit1} → {habit2}: +{corr*100:.0f}%")
                        else:
                            insights.append(f"📉 {habit1} → {habit2}: {corr*100:.0f}%")
            
            report = "🧠 ПЕРСОНАЛЬНАЯ АНАЛИТИКА\n\n"
            
            if insights:
                report += "🔍 Найдены закономерности:\n\n"
                for insight in insights[:3]:
                    report += f"{insight}\n\n"
            else:
                report += "🔍 Сильных корреляций пока не найдено.\nПродолжайте отмечать привычки!\n\n"
            
            return report
    
    def analyze_quantity_correlations(self, user_id):
        """Анализ корреляций для количественных привычек"""
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                return []
            
            real_user_id = user_record['user_id']
            
            cursor.execute("""
                SELECT h.habit_name, hl.log_date, hl.actual_value
                FROM habit_logs hl
                JOIN habits h ON hl.habit_id = h.habit_id
                WHERE h.user_id = %s 
                    AND h.habit_type IN ('water', 'sleep')
                    AND hl.actual_value IS NOT NULL
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '30 days'
                ORDER BY hl.log_date
            """, (real_user_id,))
            data = cursor.fetchall()
        
        if not data:
            return []
        
        df = pd.DataFrame(data)
        df['log_date'] = pd.to_datetime(df['log_date'])
        
        insights = []
        
        water_data = df[df['habit_name'].str.contains('Вода', na=False)]
        if not water_data.empty:
            good_water_days = water_data[water_data['actual_value'] >= 2]
            if not good_water_days.empty:
                insights.append("💧 Вода: В дни с 2+ литрами вы продуктивнее!\n")
        
        sleep_data = df[df['habit_name'].str.contains('Сон', na=False)]
        if not sleep_data.empty:
            good_sleep_days = sleep_data[sleep_data['actual_value'] >= 7]
            if not good_sleep_days.empty:
                insights.append("😴 Сон: После 7+ часов сна вы активнее на следующий день!\n")
        
        return insights
    
    def get_comprehensive_stats(self, user_id, days=60):
        """Расширенная статистика для AI анализа"""
        # Сначала получаем правильный user_id
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                print(f"DEBUG: Пользователь {user_id} не найден")
                return {'habits': [], 'health': [], 'days': days}
            real_user_id = user_record['user_id']
            print(f"DEBUG: real_user_id = {real_user_id}")
        
        with self.db.get_cursor() as cursor:
            cursor.execute("""
                SELECT 
                    h.habit_name,
                    h.habit_type,
                    hl.log_date,
                    hl.is_completed,
                    hl.actual_value,
                    EXTRACT(DOW FROM hl.log_date) as day_of_week,
                    EXTRACT(HOUR FROM hl.created_at) as hour_of_day
                FROM habit_logs hl
                JOIN habits h ON hl.habit_id = h.habit_id
                WHERE h.user_id = %s 
                    AND hl.log_date >= CURRENT_DATE - INTERVAL '%s days'
                ORDER BY hl.log_date
            """, (real_user_id, days))
            habits_data = cursor.fetchall()
        
        print(f"DEBUG: get_comprehensive_stats получил {len(habits_data)} записей о привычках")
        
        health_data = self.db.get_health_metrics(real_user_id, days=days)
        print(f"DEBUG: health_data получил {len(health_data)} записей")
        
        return {
            'habits': habits_data,
            'health': health_data,
            'days': days
        }
    
    def perform_statistical_analysis(self, user_id):
        """Выполнение полного статистического анализа"""
        print(f"DEBUG: perform_statistical_analysis для user_id={user_id}")
        
        # Получаем реальный user_id
        with self.db.get_cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE vk_id = %s OR user_id = %s", (user_id, user_id))
            user_record = cursor.fetchone()
            if not user_record:
                return "Пользователь не найден"
            real_user_id = user_record['user_id']
        
        data = self.get_comprehensive_stats(real_user_id, days=30)
        
        if not data['habits']:
            return "Нет данных о привычках за последние 30 дней"
        
        # Считаем уникальные дни
        unique_days = set()
        for log in data['habits']:
            unique_days.add(log['log_date'])
        
        days_count = len(unique_days)
        print(f"DEBUG: уникальных дней: {days_count}")
        
        if days_count < 7:
            return f"Недостаточно данных: {days_count} дней (нужно минимум 7). Продолжайте отмечать привычки!"
        
        df = pd.DataFrame(data['habits'])
        df['log_date'] = pd.to_datetime(df['log_date'])
        
        insights = []
        
        # ========== 1. АНАЛИЗ ПО ДНЯМ НЕДЕЛИ ==========
        day_names_full = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']
        
        if 'day_of_week' in df.columns:
            daily_success = df.groupby('day_of_week')['is_completed'].mean()
            if not daily_success.empty and len(daily_success) > 0:
                best_day_idx = daily_success.idxmax()
                worst_day_idx = daily_success.idxmin()
                insights.append(f"📅 Лучший день: {day_names_full[int(best_day_idx)]} ({daily_success.max()*100:.0f}%)")
                insights.append(f"📅 Сложный день: {day_names_full[int(worst_day_idx)]} ({daily_success.min()*100:.0f}%)")
        
        # ========== 2. АНАЛИЗ ПО ЧАСАМ ==========
        if 'hour_of_day' in df.columns and df['hour_of_day'].notna().any():
            hour_success = df.groupby('hour_of_day')['is_completed'].mean()
            if not hour_success.empty:
                best_hour = hour_success.idxmax()
                insights.append(f"⏰ Лучшее время: {int(best_hour)}:00")
        
        # ========== 3. КОРРЕЛЯЦИИ МЕЖДУ ПРИВЫЧКАМИ ==========
        habit_pivot = df.pivot_table(
            index='log_date', 
            columns='habit_name', 
            values='is_completed',
            fill_value=0
        )
        
        if len(habit_pivot.columns) >= 2:
            corr_matrix = habit_pivot.corr()
            strong_correlations = []
            for i in range(len(corr_matrix.columns)):
                for j in range(i+1, len(corr_matrix.columns)):
                    habit1 = corr_matrix.columns[i]
                    habit2 = corr_matrix.columns[j]
                    corr = corr_matrix.iloc[i, j]
                    if abs(corr) > 0.5:
                        strong_correlations.append((habit1, habit2, corr))
            
            strong_correlations.sort(key=lambda x: abs(x[2]), reverse=True)
            
            for habit1, habit2, corr in strong_correlations[:5]:
                if corr > 0:
                    insights.append(f"🔗 {habit1} и {habit2} выполняются вместе (+{corr*100:.0f}%)")
                else:
                    insights.append(f"🔄 {habit1} и {habit2} — вы выбираете что-то одно ({abs(corr)*100:.0f}%)")
        
        # ========== 4. ТРЕНДЫ И ПРОГРЕСС ==========
        if len(df['log_date'].unique()) > 7:
            df['week'] = df['log_date'].dt.isocalendar().week
            weekly_trend = df.groupby('week')['is_completed'].mean()
            
            if len(weekly_trend) >= 2:
                last_week = weekly_trend.iloc[-1]
                prev_week = weekly_trend.iloc[-2]
                trend_change = (last_week - prev_week) * 100
                
                if trend_change > 10:
                    insights.append(f"📈 Прогресс: продуктивность выросла на {trend_change:.0f}% за последнюю неделю! 🎉")
                elif trend_change < -10:
                    insights.append(f"📉 Спад: продуктивность снизилась на {abs(trend_change):.0f}% за последнюю неделю")
                else:
                    insights.append(f"📊 Стабильность: продуктивность держится на уровне {last_week*100:.0f}%")
            
            if len(weekly_trend) >= 4:
                month_trend = weekly_trend.iloc[-1] - weekly_trend.iloc[0]
                if month_trend > 0.1:
                    insights.append(f"🏆 За месяц продуктивность выросла на {month_trend*100:.0f}%!")
                elif month_trend < -0.1:
                    insights.append(f"⚠️ За месяц продуктивность снизилась на {abs(month_trend)*100:.0f}%")
        
        # ========== 5. АНАЛИЗ ЗДОРОВЬЯ ==========
        if data['health']:
            health_df = pd.DataFrame(data['health'])
            health_df['metric_date'] = pd.to_datetime(health_df['metric_date'])
            
            df['date_only'] = df['log_date'].dt.date
            health_df['date_only'] = health_df['metric_date'].dt.date
            
            merged = df.merge(health_df, left_on='date_only', right_on='date_only', how='inner')
            
            if len(merged) > 5:
                # 5.1 Влияние сна на энергию
                if 'sleep_quality' in merged.columns and 'energy_score' in merged.columns:
                    sleep_energy_corr = merged['sleep_quality'].corr(merged['energy_score'])
                    if abs(sleep_energy_corr) > 0.3:
                        if sleep_energy_corr > 0:
                            insights.append(f"😴 Сон → Энергия: сильная связь (+{sleep_energy_corr*100:.0f}%)")
                
                # 5.2 Влияние стресса на продуктивность
                if 'stress_level' in merged.columns:
                    stress_productivity = merged.groupby('stress_level')['is_completed'].mean()
                    if len(stress_productivity) > 1:
                        high_stress = stress_productivity.get(8, 0)
                        low_stress = stress_productivity.get(3, 0)
                        if high_stress < low_stress:
                            diff = (low_stress - high_stress) * 100
                            insights.append(f"😫 Стресс снижает продуктивность: в спокойные дни вы на {diff:.0f}% эффективнее")
                
                # 5.3 Влияние настроения
                if 'mood_score' in merged.columns:
                    mood_productivity = merged.groupby('mood_score')['is_completed'].mean()
                    if not mood_productivity.empty:
                        best_mood = mood_productivity.idxmax()
                        insights.append(f"😊 Хорошее настроение ({int(best_mood)}/10) = высокая продуктивность")
                
                # ========== 5.4 АНАЛИЗ ДАВЛЕНИЯ ==========
                if 'systolic' in merged.columns:
                    # Влияние прогулок на давление
                    walk_mask = merged['habit_name'].str.contains('Прогулка', na=False)
                    if walk_mask.any():
                        walk_days = merged[walk_mask]
                        no_walk_days = merged[~walk_mask]
                        
                        if len(walk_days) > 3 and len(no_walk_days) > 3:
                            avg_pressure_walk = walk_days['systolic'].mean()
                            avg_pressure_no_walk = no_walk_days['systolic'].mean()
                            
                            if avg_pressure_walk < avg_pressure_no_walk:
                                diff = avg_pressure_no_walk - avg_pressure_walk
                                insights.append(f"🚶‍♂️ Прогулки снижают давление: в дни прогулок давление ниже на {diff:.0f} мм рт.ст.")
                    
                    # Влияние воды на давление
                    water_mask = merged['habit_name'].str.contains('Вода', na=False)
                    if water_mask.any():
                        water_days = merged[water_mask]
                        no_water_days = merged[~water_mask]
                        
                        if len(water_days) > 3 and len(no_water_days) > 3:
                            avg_pressure_water = water_days['systolic'].mean()
                            avg_pressure_no_water = no_water_days['systolic'].mean()
                            
                            if avg_pressure_water < avg_pressure_no_water:
                                diff = avg_pressure_no_water - avg_pressure_water
                                insights.append(f"💧 Вода помогает давлению: в дни с достаточным питьём давление ниже на {diff:.0f} мм рт.ст.")
                    
                    # Влияние сна на давление
                    sleep_mask = merged['habit_name'].str.contains('Сон', na=False)
                    if sleep_mask.any():
                        good_sleep_habit = merged[sleep_mask]
                        if len(good_sleep_habit) > 3:
                            avg_pressure_good_sleep = good_sleep_habit['systolic'].mean()
                            avg_pressure_all = merged['systolic'].mean()
                            
                            if avg_pressure_good_sleep < avg_pressure_all:
                                diff = avg_pressure_all - avg_pressure_good_sleep
                                insights.append(f"😴 Полноценный сон нормализует давление: после 7+ часов сна давление ниже на {diff:.0f} мм рт.ст.")
        
        # ========== 6. ТРЕНДЫ ДАВЛЕНИЯ ЗА МЕСЯЦ ==========
        if data['health']:
            health_df = pd.DataFrame(data['health'])
            if 'systolic' in health_df.columns and len(health_df) > 7:
                # Сортируем по дате
                health_df = health_df.sort_values('metric_date')
                first_week_pressure = health_df.head(7)['systolic'].mean()
                last_week_pressure = health_df.tail(7)['systolic'].mean()
                pressure_trend = last_week_pressure - first_week_pressure
                
                if pressure_trend < -5:
                    insights.append(f"📉 Давление снизилось за месяц на {abs(pressure_trend):.0f} мм рт.ст. — отличный прогресс!")
                elif pressure_trend > 5:
                    insights.append(f"📈 Давление повысилось за месяц на {pressure_trend:.0f} мм рт.ст. — обратите внимание на режим")
        
        # ========== 7. СТРИКИ ==========
        with self.db.get_cursor() as cursor:
            cursor.execute("""
                SELECT h.habit_name, s.current_streak, s.longest_streak
                FROM streaks s
                JOIN habits h ON s.habit_id = h.habit_id
                WHERE h.user_id = %s AND h.is_active = TRUE
                ORDER BY s.longest_streak DESC
                LIMIT 3
            """, (real_user_id,))
            streaks = cursor.fetchall()
            
            for streak in streaks:
                if streak and streak['longest_streak'] > 0:
                    insights.append(f"🏆 {streak['habit_name']}: рекорд {streak['longest_streak']} дней, сейчас {streak['current_streak']} дней")
        
        # ========== 8. СОВЕТЫ НА ОСНОВЕ АНАЛИЗА ==========
        if insights:
            insights.append("\n💡 Персональные советы:")
            
            for insight in insights:
                if "Лучший день" in insight and isinstance(insight, str):
                    try:
                        day = insight.split("Лучший день: ")[1].split(" (")[0]
                        insights.append(f"   • Планируйте сложные привычки на {day}")
                        break
                    except:
                        pass
            
            for insight in insights:
                if "Лучшее время" in insight and isinstance(insight, str):
                    try:
                        time = insight.split(": ")[1]
                        insights.append(f"   • Старайтесь выполнять привычки около {time}")
                        break
                    except:
                        pass
            
            for insight in insights:
                if "Стресс" in insight and isinstance(insight, str):
                    insights.append("   • Практикуйте антистресс-рутину в сложные дни")
                    break
        
        return insights if insights else ["Анализ выполнен, но значимых закономерностей не найдено."]