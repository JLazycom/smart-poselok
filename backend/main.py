"""
КУРДУМОВО NEW — Цифровая экосистема коттеджного поселка
Бэкенд на FastAPI с AI-ядром «Курдум»
"""

import os
import sys
from pathlib import Path

# Добавляем backend в path
sys.path.insert(0, str(Path(__file__).parent))

from fastapi import FastAPI, Request, Depends, HTTPException, status, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import sqlite3
import json
import hashlib
import secrets
import subprocess
import re

# Импорт безопасности
try:
    from jose import jwt, JWTError
    from passlib.context import CryptContext
except ImportError:
    jwt = None
    JWTError = Exception
    CryptContext = None

# Конфигурация
BASE_DIR = Path(__file__).parent.parent
DB_PATH = BASE_DIR / "kurdumovo.db"
STATIC_DIR = BASE_DIR / "static"
SECRET_KEY = secrets.token_urlsafe(32)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 1440  # 24 часа

# Инициализация приложения
app = FastAPI(
    title="Курдумово New API",
    description="Цифровая экосистема коттеджного поселка с AI-помощником Курдум",
    version="1.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Монтирование статики
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Контекст шифрования паролей
if CryptContext:
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
else:
    pwd_context = None


# ==================== МОДЕЛИ ДАННЫХ ====================

class RoleBase(BaseModel):
    name_ru: str
    name_fairytale: str
    level: int
    color_hex: str = "#D4AF37"

class UserCreate(BaseModel):
    phone: str
    full_name: str
    plot_number: str
    role: str = "resident"

class UserLogin(BaseModel):
    phone: str
    name: Optional[str] = None

class ChatRequest(BaseModel):
    query: str
    context: Optional[str] = None

class ChatResponse(BaseModel):
    answer: str
    model: str
    citations: List[str] = []
    actions: List[Dict[str, Any]] = []

class BudgetEntry(BaseModel):
    type: str  # income или expense
    category: str
    amount: float
    description: str
    proof_url: Optional[str] = None

class VoteCreate(BaseModel):
    title: str
    description: str
    options: List[str]
    end_at: str

class VoteRecord(BaseModel):
    choice: str

class RequestCreate(BaseModel):
    type: str
    description: str
    photos: List[str] = []

class AdCreate(BaseModel):
    advertiser: str
    content: str
    format_type: str
    price: float
    days: int = 30


# ==================== БАЗА ДАННЫХ ====================

def get_db_connection():
    """Создание подключения к SQLite"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Инициализация базы данных"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Таблица ролей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS roles (
            id TEXT PRIMARY KEY,
            name_ru TEXT NOT NULL,
            name_fairytale TEXT NOT NULL,
            level INTEGER UNIQUE NOT NULL,
            color_hex TEXT DEFAULT '#D4AF37',
            permissions TEXT DEFAULT '{}'
        )
    ''')
    
    # Таблица пользователей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            phone TEXT UNIQUE NOT NULL,
            full_name TEXT,
            plot_number TEXT,
            role_id TEXT REFERENCES roles(id),
            coins INTEGER DEFAULT 0,
            is_verified BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица бюджета
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_ledger (
            id TEXT PRIMARY KEY,
            type TEXT CHECK(type IN ('income', 'expense')),
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            proof_url TEXT,
            approved_by TEXT REFERENCES users(id),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица новостей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS posts (
            id TEXT PRIMARY KEY,
            author_id TEXT REFERENCES users(id),
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            tags TEXT,
            likes INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица голосований
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS votes (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT,
            options TEXT NOT NULL,
            end_at TIMESTAMP NOT NULL,
            is_active BOOLEAN DEFAULT TRUE,
            created_by TEXT REFERENCES users(id),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица голосов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vote_records (
            vote_id TEXT REFERENCES votes(id),
            user_id TEXT REFERENCES users(id),
            choice TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (vote_id, user_id)
        )
    ''')
    
    # Таблица заявок
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS requests (
            id TEXT PRIMARY KEY,
            user_id TEXT REFERENCES users(id),
            type TEXT NOT NULL,
            description TEXT,
            photos TEXT DEFAULT '[]',
            status TEXT CHECK(status IN ('new', 'assigned', 'in_progress', 'done', 'rejected')) DEFAULT 'new',
            assigned_to TEXT REFERENCES users(id),
            ai_routed BOOLEAN DEFAULT FALSE,
            rating INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица достижений
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS achievements (
            user_id TEXT REFERENCES users(id),
            badge_code TEXT NOT NULL,
            unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, badge_code)
        )
    ''')
    
    # Таблица аудита
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT REFERENCES users(id),
            action TEXT NOT NULL,
            module TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Заполнение ролей по умолчанию
    default_roles = [
        ("owner", "Суверен", 8, "#8B0000"),
        ("admin", "Управитель", 7, "#4B0082"),
        ("treasurer", "Казначей", 6, "#FFD700"),
        ("foreman", "Мастер", 5, "#228B22"),
        ("guard", "Страж", 4, "#708090"),
        ("activist", "Глашатай", 3, "#FF6347"),
        ("resident", "Домохозяин", 2, "#4169E1"),
        ("tenant", "Гость", 1, "#9370DB"),
    ]
    
    for role_id, name_ru, level, color in default_roles:
        name_fairytale = {
            "owner": "Суверен",
            "admin": "Управитель", 
            "treasurer": "Казначей",
            "foreman": "Мастер",
            "guard": "Страж",
            "activist": "Глашатай",
            "resident": "Домохозяин",
            "tenant": "Гость"
        }.get(role_id, role_id)
        
        try:
            cursor.execute('''
                INSERT OR IGNORE INTO roles (id, name_ru, name_fairytale, level, color_hex)
                VALUES (?, ?, ?, ?, ?)
            ''', (role_id, name_ru, name_fairytale, level, color))
        except sqlite3.IntegrityError:
            pass
    
    conn.commit()
    conn.close()


# ==================== БЕЗОПАСНОСТЬ ====================

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Создание JWT токена"""
    if not jwt:
        return hashlib.sha256(json.dumps(data).encode()).hexdigest()
    
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def verify_token(token: str):
    """Проверка JWT токена"""
    if not jwt:
        return {"sub": token}  # Упрощённая версия без JWT
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None

def get_current_user(token: str = Form(None)):
    """Получение текущего пользователя из токена"""
    if not token:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Неверный токен")
    
    phone = payload.get("sub")
    if not phone:
        raise HTTPException(status_code=401, detail="Неверный токен")
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT u.*, r.name_ru as role_name, r.level as role_level
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.id
        WHERE u.phone = ?
    ''', (phone,))
    user = cursor.fetchone()
    conn.close()
    
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return dict(user)

def require_role(min_level: int):
    """Декоратор для проверки минимального уровня роли"""
    def checker(user: dict = Depends(get_current_user)):
        if user.get("role_level", 0) < min_level:
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        return user
    return checker


# ==================== AI ЯДРО «КУРДУМ» ====================

# Конфигурация Ollama API - проверяем несколько возможных хостов
def detect_ollama_host():
    """Автоопределение доступного хоста Ollama"""
    import httpx
    possible_hosts = [
        os.getenv("OLLAMA_HOST", ""),  # Из переменной окружения
        "http://host.docker.internal:11434",
        "http://172.17.0.1:11434",  # Docker bridge gateway
        "http://127.0.0.1:11434",
        "http://localhost:11434",
    ]
    
    for host in possible_hosts:
        if not host or host.startswith("http://") is False:
            continue
        try:
            response = httpx.get(f"{host}/api/tags", timeout=3.0)
            if response.status_code == 200:
                print(f"✅ Ollama найден: {host}")
                return host
        except Exception:
            pass
    
    print("⚠️ Ollama не найден, используем заглушку")
    return None

OLLAMA_HOST = detect_ollama_host()

def get_ollama_models_via_api():
    """Получение списка моделей через Ollama API"""
    import httpx
    if not OLLAMA_HOST:
        return []
    try:
        response = httpx.get(f"{OLLAMA_HOST}/api/tags", timeout=5.0)
        if response.status_code == 200:
            data = response.json()
            return [model["name"] for model in data.get("models", [])]
    except Exception:
        pass
    return []

def get_ollama_model(task: str = "chat"):
    """Автовыбор лучшей доступной модели Ollama"""
    models = get_ollama_models_via_api()
    
    if not models:
        return "llama3"
    
    if task == "embed":
        return next((m for m in models if "embed" in m.lower()), "nomic-embed-text")
    
    # Приоритет: qwen > llama > mistral
    for m in models:
        if "qwen" in m.lower():
            return m
    for m in models:
        if "llama" in m.lower():
            return m
    return models[0]

def query_ollama(prompt: str, model: str = None):
    """Запрос к Ollama через HTTP API"""
    import httpx
    if not OLLAMA_HOST:
        return None  # Сигнал что нужно использовать fallback
    
    if not model:
        model = get_ollama_model("chat")
    
    full_prompt = f"{SYSTEM_PROMPT}\n\nВопрос пользователя: {prompt}"
    
    try:
        response = httpx.post(
            f"{OLLAMA_HOST}/api/generate",
            json={
                "model": model,
                "prompt": full_prompt,
                "stream": False
            },
            timeout=60.0
        )
        if response.status_code == 200:
            data = response.json()
            return data.get("response", "Курдум задумался...").strip()
        else:
            return f"Курдум сейчас отдыхает в дупле 🦉 (ошибка API: {response.status_code})"
    except Exception as e:
        return f"Курдум сейчас отдыхает в дупле 🦉 (ошибка: {str(e)})"

SYSTEM_PROMPT = """Ты — Курдум, цифровой хранитель поселка Курдумово New.

ТВОЯ СУЩНОСТЬ:
• Ты — часть сообщества, а не внешний сервис
• Ты знаешь всё о жизни поселка: бюджет, правила, события, контакты
• Ты помогаешь жителям экономить время и решать задачи

ТВОИ ПРАВИЛА:
1. Отвечай кратко (до 3 предложений), если не запрошено иное
2. Никогда не выдумывай цифры, даты, тарифы. Если данных нет — честно скажи
3. Все ответы на русском. Даты в формате ДД.ММ.ГГГГ. Суммы с пробелами: 12 500 ₽
4. Добавляй лёгкий фольклорный акцент, но не переигрывай

ТВОИ ВОЗМОЖНОСТИ:
• 📄 Генерировать: заявления, жалобы, запросы
• 🔍 Искать: в правилах, новостях, контактах
• 📋 Создавать: заявки в УК, предложения на голосование
• 💬 Объяснять: сложные термины простыми словами

Отвечай дружелюбно, с заботой о жителях."""


# ==================== МАРШРУТЫ ====================

@app.on_event("startup")
async def startup_event():
    """Инициализация при запуске"""
    init_db()
    print("🦉 Курдумово New запущен!")
    print(f"📊 База данных: {DB_PATH}")
    print(f"🎨 Статика: {STATIC_DIR}")


@app.get("/", response_class=HTMLResponse)
async def root():
    """Главная страница"""
    static_exists = STATIC_DIR.exists()
    
    html = f"""
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Курдумово New — Цифровой поселок</title>
    <link rel="stylesheet" href="/static/css/style.css">
    <style>
        :root {{
            --primary: #4F46E5;
            --primary-dark: #4338CA;
            --secondary: #10B981;
            --accent: #F59E0B;
            --bg-dark: #0F172A;
            --bg-card: rgba(30, 41, 59, 0.7);
            --text-primary: #F8FAFC;
            --text-secondary: #94A3B8;
            --gold: #D4AF37;
        }}
        
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, var(--bg-dark) 0%, #1E293B 100%);
            color: var(--text-primary);
            min-height: 100vh;
            overflow-x: hidden;
        }}
        
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            padding: 2rem;
        }}
        
        header {{
            text-align: center;
            padding: 3rem 0;
            position: relative;
        }}
        
        .logo {{
            font-size: 4rem;
            margin-bottom: 1rem;
            animation: float 3s ease-in-out infinite;
        }}
        
        @keyframes float {{
            0%, 100% {{ transform: translateY(0); }}
            50% {{ transform: translateY(-10px); }}
        }}
        
        h1 {{
            font-size: 2.5rem;
            margin-bottom: 0.5rem;
            background: linear-gradient(135deg, var(--gold), #FFE57C);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        
        .subtitle {{
            color: var(--text-secondary);
            font-size: 1.2rem;
        }}
        
        .auth-card {{
            background: var(--bg-card);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(212, 175, 55, 0.3);
            border-radius: 20px;
            padding: 2rem;
            max-width: 400px;
            margin: 2rem auto;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
        }}
        
        .auth-card h2 {{
            text-align: center;
            margin-bottom: 1.5rem;
            color: var(--gold);
        }}
        
        .form-group {{
            margin-bottom: 1.5rem;
        }}
        
        label {{
            display: block;
            margin-bottom: 0.5rem;
            color: var(--text-secondary);
        }}
        
        input {{
            width: 100%;
            padding: 0.75rem;
            border: 1px solid rgba(212, 175, 55, 0.3);
            border-radius: 10px;
            background: rgba(15, 23, 42, 0.5);
            color: var(--text-primary);
            font-size: 1rem;
        }}
        
        input:focus {{
            outline: none;
            border-color: var(--gold);
            box-shadow: 0 0 10px rgba(212, 175, 55, 0.3);
        }}
        
        button {{
            width: 100%;
            padding: 1rem;
            background: linear-gradient(135deg, var(--primary), var(--primary-dark));
            border: none;
            border-radius: 10px;
            color: white;
            font-size: 1.1rem;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s ease;
        }}
        
        button:hover {{
            transform: translateY(-2px);
            box-shadow: 0 4px 20px rgba(79, 70, 229, 0.4);
        }}
        
        .features {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 1.5rem;
            margin-top: 3rem;
        }}
        
        .feature-card {{
            background: var(--bg-card);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(212, 175, 55, 0.2);
            border-radius: 15px;
            padding: 1.5rem;
            text-align: center;
            transition: transform 0.3s ease;
        }}
        
        .feature-card:hover {{
            transform: translateY(-5px);
        }}
        
        .feature-icon {{
            font-size: 2.5rem;
            margin-bottom: 1rem;
        }}
        
        .feature-title {{
            color: var(--gold);
            margin-bottom: 0.5rem;
        }}
        
        .feature-desc {{
            color: var(--text-secondary);
            font-size: 0.9rem;
        }}
        
        .sparkles {{
            position: fixed;
            pointer-events: none;
            z-index: 1000;
        }}
        
        .hidden {{
            display: none;
        }}
        
        #dashboard {{
            margin-top: 2rem;
        }}
        
        .dashboard-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 1.5rem;
        }}
        
        .dash-card {{
            background: var(--bg-card);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(212, 175, 55, 0.2);
            border-radius: 15px;
            padding: 1.5rem;
        }}
        
        .dash-card h3 {{
            color: var(--gold);
            margin-bottom: 1rem;
        }}
        
        .chat-container {{
            background: rgba(15, 23, 42, 0.8);
            border-radius: 10px;
            padding: 1rem;
            height: 300px;
            overflow-y: auto;
            margin-bottom: 1rem;
        }}
        
        .message {{
            margin-bottom: 1rem;
            padding: 0.75rem;
            border-radius: 10px;
        }}
        
        .message.user {{
            background: rgba(79, 70, 229, 0.3);
            margin-left: 20%;
        }}
        
        .message.kurdum {{
            background: rgba(16, 185, 129, 0.3);
            margin-right: 20%;
        }}
        
        .budget-summary {{
            display: flex;
            justify-content: space-around;
            margin-top: 1rem;
        }}
        
        .budget-item {{
            text-align: center;
        }}
        
        .budget-value {{
            font-size: 1.5rem;
            font-weight: bold;
            color: var(--gold);
        }}
        
        .budget-label {{
            color: var(--text-secondary);
            font-size: 0.9rem;
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div class="logo">🦉</div>
            <h1>Курдумово New</h1>
            <p class="subtitle">Цифровая экосистема коттеджного поселка</p>
        </header>
        
        <!-- Форма авторизации -->
        <div class="auth-card" id="authForm">
            <h2>✨ Добро пожаловать</h2>
            <form id="loginForm">
                <div class="form-group">
                    <label for="phone">📱 Телефон</label>
                    <input type="tel" id="phone" name="phone" placeholder="+7 (999) 123-45-67" required>
                </div>
                <div class="form-group">
                    <label for="name">👤 Имя</label>
                    <input type="text" id="name" name="name" placeholder="Иван Петров" required>
                </div>
                <div class="form-group">
                    <label for="plot">🏡 Номер участка</label>
                    <input type="text" id="plot" name="plot" placeholder="12" required>
                </div>
                <button type="submit">Войти в сказку ✨</button>
            </form>
        </div>
        
        <!-- Панель управления -->
        <div id="dashboard" class="hidden">
            <div style="text-align: center; margin-bottom: 2rem;">
                <h2 id="welcomeUser"></h2>
                <p style="color: var(--gold);">✨ Курдумики: <span id="userCoins">0</span></p>
                <button onclick="logout()" style="width: auto; margin-top: 1rem; padding: 0.5rem 2rem;">Выйти</button>
            </div>
            
            <div class="dashboard-grid">
                <!-- Курдум AI -->
                <div class="dash-card">
                    <h3>🦉 Курдум AI</h3>
                    <div class="chat-container" id="chatMessages">
                        <div class="message kurdum">
                            Здравствуй! Я Курдум, твой лесной помощник. Чем могу помочь? 🌲✨
                        </div>
                    </div>
                    <form id="chatForm" style="display: flex; gap: 0.5rem;">
                        <input type="text" id="chatInput" placeholder="Спроси Курдума..." style="flex: 1;">
                        <button type="submit" style="width: auto;">➤</button>
                    </form>
                </div>
                
                <!-- Бюджет -->
                <div class="dash-card">
                    <h3>💰 Прозрачный бюджет</h3>
                    <div class="budget-summary" id="budgetSummary">
                        <div class="budget-item">
                            <div class="budget-value" id="totalIncome">0 ₽</div>
                            <div class="budget-label">Доходы</div>
                        </div>
                        <div class="budget-item">
                            <div class="budget-value" id="totalExpense">0 ₽</div>
                            <div class="budget-label">Расходы</div>
                        </div>
                    </div>
                    <div id="budgetDetails" style="margin-top: 1rem; max-height: 200px; overflow-y: auto;"></div>
                </div>
                
                <!-- Заявки -->
                <div class="dash-card">
                    <h3>🔧 Заявки</h3>
                    <form id="requestForm">
                        <div class="form-group">
                            <label for="reqType">Тип заявки</label>
                            <select id="reqType" style="width: 100%; padding: 0.75rem; border-radius: 10px; background: rgba(15, 23, 42, 0.5); color: var(--text-primary); border: 1px solid rgba(212, 175, 55, 0.3);">
                                <option value="repair">🚧 Ремонт</option>
                                <option value="utilities">💧 Коммуникации</option>
                                <option value="security">🛡️ Безопасность</option>
                                <option value="other">❓ Другое</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="reqDesc">Описание</label>
                            <textarea id="reqDesc" rows="3" style="width: 100%; padding: 0.75rem; border-radius: 10px; background: rgba(15, 23, 42, 0.5); color: var(--text-primary); border: 1px solid rgba(212, 175, 55, 0.3);"></textarea>
                        </div>
                        <button type="submit">Создать заявку</button>
                    </form>
                </div>
            </div>
        </div>
        
        <!-- Особенности -->
        <div class="features">
            <div class="feature-card">
                <div class="feature-icon">🦉</div>
                <div class="feature-title">AI-помощник</div>
                <div class="feature-desc">Курдум ответит на вопросы и поможет с документами</div>
            </div>
            <div class="feature-card">
                <div class="feature-icon">💰</div>
                <div class="feature-title">Прозрачный бюджет</div>
                <div class="feature-desc">Каждая копейка на виду у всех жителей</div>
            </div>
            <div class="feature-card">
                <div class="feature-icon">🗳️</div>
                <div class="feature-title">Голосования</div>
                <div class="feature-desc">Участвуйте в управлении поселком онлайн</div>
            </div>
            <div class="feature-card">
                <div class="feature-icon">🎮</div>
                <div class="feature-title">Геймификация</div>
                <div class="feature-desc">Зарабатывайте курдумики и достижения</div>
            </div>
        </div>
    </div>
    
    <script>
        let authToken = localStorage.getItem('kurdum_token');
        let currentUser = null;
        
        // Проверка авторизации при загрузке
        if (authToken) {{
            loadDashboard();
        }}
        
        // Авторизация
        document.getElementById('loginForm').addEventListener('submit', async (e) => {{
            e.preventDefault();
            
            const formData = new FormData(e.target);
            const data = Object.fromEntries(formData);
            
            const params = new URLSearchParams();
            params.append('phone', data.phone);
            if (data.name) params.append('name', data.name);
            if (data.plot) params.append('plot', data.plot);
            
            try {{
                const response = await fetch('/api/auth/login', {{
                    method: 'POST',
                    headers: {{ 'Content-Type': 'application/x-www-form-urlencoded' }},
                    body: params
                }});
                
                const result = await response.json();
                
                if (response.ok) {{
                    authToken = result.token;
                    currentUser = result.user;
                    localStorage.setItem('kurdum_token', authToken);
                    showSparkles();
                    loadDashboard();
                }} else {{
                    alert(result.detail || 'Ошибка входа');
                }}
            }} catch (error) {{
                alert('Ошибка соединения: ' + error.message);
            }}
        }});
        
        // Загрузка панели
        async function loadDashboard() {{
            document.getElementById('authForm').classList.add('hidden');
            document.getElementById('dashboard').classList.remove('hidden');
            
            if (currentUser) {{
                document.getElementById('welcomeUser').textContent = `Добро пожаловать, ${{currentUser.full_name}}!`;
                document.getElementById('userCoins').textContent = currentUser.coins || 0;
            }}
            
            loadBudget();
        }}
        
        // Выход
        function logout() {{
            localStorage.removeItem('kurdum_token');
            authToken = null;
            currentUser = null;
            location.reload();
        }}
        
        // Чат с Курдумом
        document.getElementById('chatForm').addEventListener('submit', async (e) => {{
            e.preventDefault();
            
            const input = document.getElementById('chatInput');
            const query = input.value.trim();
            if (!query) return;
            
            const chatContainer = document.getElementById('chatMessages');
            
            // Сообщение пользователя
            chatContainer.innerHTML += `<div class="message user">${{query}}</div>`;
            input.value = '';
            chatContainer.scrollTop = chatContainer.scrollHeight;
            
            // Индикатор набора
            const thinkingId = 'thinking-' + Date.now();
            chatContainer.innerHTML += `<div class="message kurdum" id="${{thinkingId}}">🦉 Курдум думает...</div>`;
            chatContainer.scrollTop = chatContainer.scrollHeight;
            
            try {{
                const response = await fetch('/api/chat', {{
                    method: 'POST',
                    headers: {{ 
                        'Content-Type': 'application/json',
                        'Authorization': authToken
                    }},
                    body: JSON.stringify({{ query }})
                }});
                
                const result = await response.json();
                
                document.getElementById(thinkingId).remove();
                chatContainer.innerHTML += `<div class="message kurdum">${{result.answer}}</div>`;
                chatContainer.scrollTop = chatContainer.scrollHeight;
            }} catch (error) {{
                document.getElementById(thinkingId).textContent = 'Курдум спрятался в дупло 🦉 (ошибка соединения)';
            }}
        }});
        
        // Создание заявки
        document.getElementById('requestForm').addEventListener('submit', async (e) => {{
            e.preventDefault();
            
            const type = document.getElementById('reqType').value;
            const description = document.getElementById('reqDesc').value.trim();
            
            if (!description) {{
                alert('Введите описание заявки');
                return;
            }}
            
            try {{
                const response = await fetch('/api/requests', {{
                    method: 'POST',
                    headers: {{ 
                        'Content-Type': 'application/json',
                        'Authorization': authToken
                    }},
                    body: JSON.stringify({{ type, description }})
                }});
                
                const result = await response.json();
                
                if (response.ok) {{
                    alert('✅ Заявка создана! +10 ✨');
                    document.getElementById('reqDesc').value = '';
                }} else {{
                    alert(result.detail || 'Ошибка создания заявки');
                }}
            }} catch (error) {{
                alert('Ошибка: ' + error.message);
            }}
        }});
        
        // Загрузка бюджета
        async function loadBudget() {{
            try {{
                const response = await fetch('/api/budget', {{
                    headers: {{ 'Authorization': authToken }}
                }});
                
                if (response.ok) {{
                    const data = await response.json();
                    
                    let totalIncome = 0;
                    let totalExpense = 0;
                    
                    if (data.entries) {{
                        data.entries.forEach(entry => {{
                            if (entry.type === 'income') {{
                                totalIncome += parseFloat(entry.amount);
                            }} else {{
                                totalExpense += parseFloat(entry.amount);
                            }}
                        }});
                        
                        // Показать последние записи
                        const detailsDiv = document.getElementById('budgetDetails');
                        detailsDiv.innerHTML = data.entries.slice(0, 5).map(entry => `
                            <div style="padding: 0.5rem; border-bottom: 1px solid rgba(212, 175, 55, 0.2);">
                                <div style="color: ${{entry.type === 'income' ? 'var(--secondary)' : 'var(--accent)'}}">
                                    ${{entry.type === 'income' ? '+' : '-'}}${{parseFloat(entry.amount).toLocaleString('ru-RU')}} ₽
                                </div>
                                <div style="font-size: 0.9rem; color: var(--text-secondary);">${{entry.category}}</div>
                                <div style="font-size: 0.8rem; color: var(--text-secondary);">${{entry.description}}</div>
                            </div>
                        `).join('');
                    }}
                    
                    document.getElementById('totalIncome').textContent = totalIncome.toLocaleString('ru-RU') + ' ₽';
                    document.getElementById('totalExpense').textContent = totalExpense.toLocaleString('ru-RU') + ' ₽';
                }}
            }} catch (error) {{
                console.error('Ошибка загрузки бюджета:', error);
            }}
        }}
        
        // Эффект светлячков
        function showSparkles() {{
            for (let i = 0; i < 20; i++) {{
                setTimeout(() => {{
                    const sparkle = document.createElement('div');
                    sparkle.className = 'sparkles';
                    sparkle.textContent = '✨';
                    sparkle.style.left = Math.random() * 100 + 'vw';
                    sparkle.style.top = Math.random() * 100 + 'vh';
                    sparkle.style.fontSize = (Math.random() * 20 + 10) + 'px';
                    sparkle.style.position = 'fixed';
                    sparkle.style.pointerEvents = 'none';
                    sparkle.style.zIndex = '1000';
                    sparkle.style.animation = 'float 2s ease-out';
                    document.body.appendChild(sparkle);
                    
                    setTimeout(() => sparkle.remove(), 2000);
                }}, i * 100);
            }}
        }}
    </script>
</body>
</html>
    """
    return html


@app.post("/api/auth/login")
async def login(
    phone: str = Form(...),
    name: Optional[str] = Form(None),
    plot: Optional[str] = Form(None)
):
    """Авторизация / регистрация пользователя"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Поиск существующего пользователя
    cursor.execute('SELECT * FROM users WHERE phone = ?', (phone,))
    user = cursor.fetchone()
    
    if user:
        # Существующий пользователь
        user_dict = dict(user)
        message = f"С возвращением, {user_dict['full_name']}!"
        
        # Начисление за вход
        if user_dict['coins'] is None:
            user_dict['coins'] = 0
        user_dict['coins'] += 5
        cursor.execute('UPDATE users SET coins = ? WHERE phone = ?', (user_dict['coins'], phone))
        conn.commit()
    else:
        # Новый пользователь
        user_id = secrets.token_hex(16)
        
        cursor.execute('''
            INSERT INTO users (id, phone, full_name, plot_number, role_id, coins)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (user_id, phone, name or "Житель", plot or "N/A", "resident", 20))
        
        user_dict = {
            "id": user_id,
            "phone": phone,
            "full_name": name or "Житель",
            "plot_number": plot or "N/A",
            "role_name": "Домохозяин",
            "role_level": 2,
            "coins": 20
        }
        
        message = f"Добро пожаловать в Курдумово New, {name}! +20 ✨"
        conn.commit()
    
    # Создание токена
    access_token = create_access_token(
        data={"sub": phone},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    
    # Логирование
    cursor.execute('''
        INSERT INTO audit_log (user_id, action, module, new_value, ip_address)
        VALUES (?, ?, ?, ?, ?)
    ''', (user_dict["id"], "login", "auth", json.dumps({"success": True}), "127.0.0.1"))
    conn.commit()
    conn.close()
    
    return {
        "token": access_token,
        "message": message,
        "user": user_dict
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat_with_kurdum(
    request_data: ChatRequest,
    user: dict = Depends(get_current_user)
):
    """Диалог с AI-помощником Курдумом"""
    query = request_data.query
    context = request_data.context or ""
    
    # Формирование промпта
    prompt = f"""{SYSTEM_PROMPT}

ПОЛЬЗОВАТЕЛЬ: {user['full_name']} (участок {user['plot_number']})
КОНТЕКСТ: {context}

ВОПРОС: {query}

Ответ:"""
    
    # Запрос к Ollama (если доступен)
    model = get_ollama_model("chat")
    
    try:
        # Пробуем использовать Ollama
        answer = query_ollama(prompt, model)
    except Exception:
        # Fallback на простые ответы
        answer = generate_simple_response(query, user)
    
    # Определение действий
    actions = []
    if "заявлен" in query.lower() or "заявк" in query.lower():
        actions.append({
            "label": "📤 Создать заявку",
            "action": "/api/requests",
            "method": "POST"
        })
    if "бюджет" in query.lower() or "деньг" in query.lower():
        actions.append({
            "label": "💰 Посмотреть бюджет",
            "action": "/api/budget",
            "method": "GET"
        })
    
    return ChatResponse(
        answer=answer,
        model=model,
        citations=[],
        actions=actions
    )


def generate_simple_response(query: str, user: dict) -> str:
    """Простые ответы без Ollama"""
    query_lower = query.lower()
    
    if "привет" in query_lower or "здравствуй" in query_lower:
        return f"Здравствуй, {user['full_name']}! Чем могу помочь? 🦉✨"
    
    if "бюджет" in query_lower:
        return "Бюджет поселка прозрачен как родниковая вода 💧 Проверь раздел 'Прозрачный бюджет' на главной!"
    
    if "заявк" in query_lower:
        return "Чтобы подать заявку, выбери тип проблемы и опиши её подробно. Мастера уже ждут! 🔧"
    
    if "голосова" in query_lower:
        return "Голосования проходят в разделе 'Вече'. Каждый житель может повлиять на судьбу поселка! 🗳️"
    
    if "правила" in query_lower or "устав" in query_lower:
        return "Правила поселка можно найти в разделе 'Документы'. Главное — уважай соседей и природу! 🌲"
    
    return "Интересный вопрос! Давай разберёмся вместе. Попробуй спросить по-другому или уточни детали 🦉"


@app.get("/api/budget")
async def get_budget(user: dict = Depends(get_current_user)):
    """Получение данных о бюджете"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Для обычных жителей — только агрегированные данные
    if user.get("role_level", 0) < 6:  # Менее Казначея
        cursor.execute('''
            SELECT type, category, SUM(amount) as total
            FROM budget_ledger
            GROUP BY type, category
        ''')
        summary = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return {"summary": summary}
    
    # Для Казначея+ — полные данные
    cursor.execute('''
        SELECT * FROM budget_ledger
        ORDER BY created_at DESC
        LIMIT 50
    ''')
    entries = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    return {"entries": entries}


@app.post("/api/budget")
async def add_budget_entry(
    entry: BudgetEntry,
    user: dict = Depends(require_role(6))  # Требуется роль Казначея+
):
    """Добавление записи в бюджет (только для Казначея+)"""
    entry_id = secrets.token_hex(16)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO budget_ledger (id, type, category, amount, description, proof_url, approved_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (entry_id, entry.type, entry.category, entry.amount, entry.description, entry.proof_url, user["id"]))
    
    # Аудит
    cursor.execute('''
        INSERT INTO audit_log (user_id, action, module, new_value)
        VALUES (?, ?, ?, ?)
    ''', (user["id"], "add_budget_entry", "finance", json.dumps(entry.dict())))
    
    conn.commit()
    conn.close()
    
    return {"status": "ok", "message": "Запись добавлена в бюджет"}


@app.get("/api/votes")
async def get_votes(user: dict = Depends(get_current_user)):
    """Получение списка голосований"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT * FROM votes
        WHERE is_active = TRUE OR end_at >= datetime('now')
        ORDER BY created_at DESC
    ''')
    votes = []
    for row in cursor.fetchall():
        vote = dict(row)
        vote["options"] = json.loads(vote["options"])
        
        # Получение результатов
        cursor.execute('''
            SELECT choice, COUNT(*) as count
            FROM vote_records
            WHERE vote_id = ?
            GROUP BY choice
        ''', (vote["id"],))
        vote["results"] = {row["choice"]: row["count"] for row in cursor.fetchall()}
        
        votes.append(vote)
    
    conn.close()
    return votes


@app.post("/api/votes/{vote_id}/vote")
async def cast_vote(
    vote_id: str,
    vote_data: VoteRecord,
    user: dict = Depends(get_current_user)
):
    """Голосование"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Проверка, не голосовал ли уже
    cursor.execute('''
        SELECT * FROM vote_records WHERE vote_id = ? AND user_id = ?
    ''', (vote_id, user["id"]))
    
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail="Вы уже голосовали")
    
    # Запись голоса
    cursor.execute('''
        INSERT INTO vote_records (vote_id, user_id, choice)
        VALUES (?, ?, ?)
    ''', (vote_id, user["id"], vote_data.choice))
    
    # Начисление курдумиков
    cursor.execute('UPDATE users SET coins = coins + 20 WHERE id = ?', (user["id"],))
    
    # Аудит
    cursor.execute('''
        INSERT INTO audit_log (user_id, action, module, new_value)
        VALUES (?, ?, ?, ?)
    ''', (user["id"], "vote", "governance", json.dumps({"vote_id": vote_id, "choice": vote_data.choice})))
    
    conn.commit()
    conn.close()
    
    return {"status": "ok", "message": "Голос принят! +20 ✨"}


@app.post("/api/requests")
async def create_request(
    request_data: RequestCreate,
    user: dict = Depends(get_current_user)
):
    """Создание заявки"""
    request_id = secrets.token_hex(16)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO requests (id, user_id, type, description, photos, status)
        VALUES (?, ?, ?, ?, ?, 'new')
    ''', (request_id, user["id"], request_data.type, request_data.description, json.dumps(request_data.photos)))
    
    # Начисление курдумиков
    cursor.execute('UPDATE users SET coins = coins + 10 WHERE id = ?', (user["id"],))
    
    conn.commit()
    conn.close()
    
    return {
        "status": "ok",
        "request_id": request_id,
        "message": "Заявка создана! +10 ✨"
    }


@app.get("/api/requests")
async def get_requests(user: dict = Depends(get_current_user)):
    """Получение списка заявок"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Обычные жители видят только свои
    if user.get("role_level", 0) < 5:
        cursor.execute('''
            SELECT * FROM requests WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (user["id"],))
    else:
        cursor.execute('''
            SELECT * FROM requests ORDER BY created_at DESC LIMIT 50
        ''')
    
    requests = []
    for row in cursor.fetchall():
        req = dict(row)
        req["photos"] = json.loads(req["photos"])
        requests.append(req)
    
    conn.close()
    return requests


@app.post("/api/ads")
async def create_ad(
    ad_data: AdCreate,
    user: dict = Depends(get_current_user)
):
    """Размещение рекламы"""
    ad_id = secrets.token_hex(16)
    start_at = datetime.now()
    end_at = start_at + timedelta(days=ad_data.days)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Добавление дохода в бюджет
    budget_id = secrets.token_hex(16)
    cursor.execute('''
        INSERT INTO budget_ledger (id, type, category, amount, description, approved_by)
        VALUES (?, 'income', 'ads', ?, ?, ?)
    ''', (budget_id, ad_data.price, f"Реклама: {ad_data.advertiser}", user["id"]))
    
    conn.commit()
    conn.close()
    
    return {
        "status": "ok",
        "message": f"Реклама размещена. {ad_data.price} ₽ зачислены в бюджет поселка."
    }


@app.get("/api/profile")
async def get_profile(user: dict = Depends(get_current_user)):
    """Получение профиля пользователя"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Достижения
    cursor.execute('''
        SELECT badge_code, unlocked_at FROM achievements WHERE user_id = ?
    ''', (user["id"],))
    achievements = [dict(row) for row in cursor.fetchall()]
    
    # Статистика
    cursor.execute('SELECT COUNT(*) as count FROM requests WHERE user_id = ?', (user["id"],))
    requests_count = cursor.fetchone()["count"]
    
    cursor.execute('SELECT COUNT(*) as count FROM vote_records WHERE user_id = ?', (user["id"],))
    votes_count = cursor.fetchone()["count"]
    
    conn.close()
    
    return {
        **user,
        "achievements": achievements,
        "stats": {
            "requests": requests_count,
            "votes": votes_count
        }
    }


@app.get("/health")
async def health_check():
    """Проверка здоровья системы"""
    model = get_ollama_model("chat")
    return {
        "status": "ok",
        "model": model,
        "timestamp": datetime.now().isoformat()
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001, reload=True)
