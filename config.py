import os
from dotenv import load_dotenv

load_dotenv()

# VK API настройки
VK_TOKEN = os.getenv('VK_TOKEN')
GROUP_ID = os.getenv('GROUP_ID')
API_VERSION = '5.131'

# База данных - теперь postgres
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'port': os.getenv('DB_PORT', '5432'),
    'database': os.getenv('DB_NAME', 'postgres'),  # изменено с habit_bot на postgres
    'user': os.getenv('DB_USER', 'postgres'),
    'password': os.getenv('DB_PASSWORD', '')
}

# Настройки бота
BOT_NAME = "Habit Tracker"
MAX_HABITS_PER_USER = 20
REMINDER_CHECK_INTERVAL = 60  # секунд