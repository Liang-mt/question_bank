"""
数据库模块 - 管理题库数据的存储和检索
"""
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path


DB_PATH = Path(__file__).parent / "data" / "question_bank.db"


def get_connection():
    """获取数据库连接"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """初始化数据库表结构"""
    conn = get_connection()
    cursor = conn.cursor()

    # 文档表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            file_type TEXT NOT NULL,
            upload_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            content_preview TEXT
        )
    """)

    # 题库表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_sets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER,
            title TEXT NOT NULL,
            description TEXT,
            question_count INTEGER DEFAULT 0,
            created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    """)

    # 题目表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_set_id INTEGER NOT NULL,
            question_type TEXT NOT NULL,
            question_text TEXT NOT NULL,
            options TEXT,
            correct_answer TEXT NOT NULL,
            explanation TEXT,
            difficulty INTEGER DEFAULT 3,
            FOREIGN KEY (question_set_id) REFERENCES question_sets(id)
        )
    """)

    # 学习记录表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS study_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            is_correct BOOLEAN NOT NULL,
            study_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            response_time_ms INTEGER,
            FOREIGN KEY (question_id) REFERENCES questions(id)
        )
    """)

    # 间隔重复表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS spaced_repetition (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL UNIQUE,
            ease_factor REAL DEFAULT 2.5,
            interval_days INTEGER DEFAULT 1,
            repetitions INTEGER DEFAULT 0,
            next_review DATE,
            last_review TIMESTAMP,
            FOREIGN KEY (question_id) REFERENCES questions(id)
        )
    """)

    # 标签表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
    """)

    # 题目-标签关联表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_tags (
            question_id INTEGER NOT NULL,
            tag_id INTEGER NOT NULL,
            PRIMARY KEY (question_id, tag_id),
            FOREIGN KEY (question_id) REFERENCES questions(id),
            FOREIGN KEY (tag_id) REFERENCES tags(id)
        )
    """)

    conn.commit()
    conn.close()


# ========== 文档操作 ==========

def add_document(filename, file_type, content_preview=""):
    """添加文档记录"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO documents (filename, file_type, content_preview) VALUES (?, ?, ?)",
        (filename, file_type, content_preview)
    )
    doc_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return doc_id


def get_documents():
    """获取所有文档"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM documents ORDER BY upload_time DESC")
    docs = cursor.fetchall()
    conn.close()
    return [dict(doc) for doc in docs]


# ========== 题库操作 ==========

def create_question_set(document_id, title, description=""):
    """创建题库"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO question_sets (document_id, title, description) VALUES (?, ?, ?)",
        (document_id, title, description)
    )
    set_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return set_id


def get_question_sets():
    """获取所有题库"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT qs.*, d.filename,
               (SELECT COUNT(*) FROM questions q WHERE q.question_set_id = qs.id) as question_count
        FROM question_sets qs
        LEFT JOIN documents d ON qs.document_id = d.id
        ORDER BY qs.created_time DESC
    """)
    sets = cursor.fetchall()
    conn.close()
    return [dict(s) for s in sets]


def get_question_set(set_id):
    """获取单个题库"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT qs.*, d.filename,
               (SELECT COUNT(*) FROM questions q WHERE q.question_set_id = qs.id) as question_count
        FROM question_sets qs
        LEFT JOIN documents d ON qs.document_id = d.id
        WHERE qs.id = ?
    """, (set_id,))
    s = cursor.fetchone()
    conn.close()
    return dict(s) if s else None


def update_question_set_name(set_id, new_title):
    """更新题库名称"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE question_sets SET title = ? WHERE id = ?", (new_title, set_id))
    conn.commit()
    conn.close()


def delete_question_set(set_id):
    """删除题库及其所有题目"""
    conn = get_connection()
    cursor = conn.cursor()

    # 删除间隔重复记录
    cursor.execute("""
        DELETE FROM spaced_repetition
        WHERE question_id IN (SELECT id FROM questions WHERE question_set_id = ?)
    """, (set_id,))

    # 删除学习记录
    cursor.execute("""
        DELETE FROM study_records
        WHERE question_id IN (SELECT id FROM questions WHERE question_set_id = ?)
    """, (set_id,))

    # 删除题目-标签关联
    cursor.execute("""
        DELETE FROM question_tags
        WHERE question_id IN (SELECT id FROM questions WHERE question_set_id = ?)
    """, (set_id,))

    # 删除题目
    cursor.execute("DELETE FROM questions WHERE question_set_id = ?", (set_id,))

    # 删除题库
    cursor.execute("DELETE FROM question_sets WHERE id = ?", (set_id,))

    conn.commit()
    conn.close()


# ========== 题目操作 ==========

def add_question(question_set_id, question_type, question_text,
                 options=None, correct_answer="", explanation="", difficulty=3):
    """添加题目"""
    conn = get_connection()
    cursor = conn.cursor()

    options_json = json.dumps(options, ensure_ascii=False) if options else None

    cursor.execute("""
        INSERT INTO questions
        (question_set_id, question_type, question_text, options, correct_answer, explanation, difficulty)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (question_set_id, question_type, question_text, options_json,
          correct_answer, explanation, difficulty))

    question_id = cursor.lastrowid

    # 更新题库题目数量
    cursor.execute("""
        UPDATE question_sets
        SET question_count = (SELECT COUNT(*) FROM questions WHERE question_set_id = ?)
        WHERE id = ?
    """, (question_set_id, question_set_id))

    # 初始化间隔重复记录
    cursor.execute("""
        INSERT INTO spaced_repetition (question_id, next_review)
        VALUES (?, DATE('now'))
    """, (question_id,))

    conn.commit()
    conn.close()
    return question_id


def add_questions_batch(question_set_id, questions):
    """批量添加题目"""
    conn = get_connection()
    cursor = conn.cursor()

    for q in questions:
        options_json = json.dumps(q.get('options'), ensure_ascii=False) if q.get('options') else None

        cursor.execute("""
            INSERT INTO questions
            (question_set_id, question_type, question_text, options, correct_answer, explanation, difficulty)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (question_set_id, q['question_type'], q['question_text'],
              options_json, q['correct_answer'], q.get('explanation', ''), q.get('difficulty', 3)))

        question_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO spaced_repetition (question_id, next_review)
            VALUES (?, DATE('now'))
        """, (question_id,))

    # 更新题库题目数量
    cursor.execute("""
        UPDATE question_sets
        SET question_count = (SELECT COUNT(*) FROM questions WHERE question_set_id = ?)
        WHERE id = ?
    """, (question_set_id, question_set_id))

    conn.commit()
    conn.close()


def get_questions(set_id=None):
    """获取题目"""
    conn = get_connection()
    cursor = conn.cursor()

    if set_id:
        cursor.execute("SELECT * FROM questions WHERE question_set_id = ? ORDER BY id", (set_id,))
    else:
        cursor.execute("SELECT * FROM questions ORDER BY id")

    questions = cursor.fetchall()
    conn.close()

    result = []
    for q in questions:
        q_dict = dict(q)
        if q_dict['options']:
            q_dict['options'] = json.loads(q_dict['options'])
        result.append(q_dict)

    return result


def get_question(question_id):
    """获取单个题目"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM questions WHERE id = ?", (question_id,))
    q = cursor.fetchone()
    conn.close()

    if q:
        q_dict = dict(q)
        if q_dict['options']:
            q_dict['options'] = json.loads(q_dict['options'])
        return q_dict
    return None


# ========== 学习记录 ==========

def record_study(question_id, is_correct, response_time_ms=None):
    """记录学习情况"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO study_records (question_id, is_correct, response_time_ms)
        VALUES (?, ?, ?)
    """, (question_id, is_correct, response_time_ms))
    conn.commit()
    conn.close()


def get_progress(set_id):
    """获取题库学习进度 {question_id: is_correct}"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT sr.question_id, sr.is_correct
        FROM study_records sr
        JOIN questions q ON sr.question_id = q.id
        WHERE q.question_set_id = ?
        ORDER BY sr.study_time DESC
    """, (set_id,))
    progress = {}
    for row in cursor.fetchall():
        if row['question_id'] not in progress:
            progress[row['question_id']] = bool(row['is_correct'])
    conn.close()
    return progress


def reset_progress(set_id):
    """重置题库学习进度"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        DELETE FROM study_records WHERE question_id IN (
            SELECT id FROM questions WHERE question_set_id = ?
        )
    """, (set_id,))
    cursor.execute("""
        DELETE FROM spaced_repetition WHERE question_id IN (
            SELECT id FROM questions WHERE question_set_id = ?
        )
    """, (set_id,))
    conn.commit()
    conn.close()


def get_study_stats(set_id=None):
    """获取学习统计"""
    conn = get_connection()
    cursor = conn.cursor()

    if set_id:
        cursor.execute("""
            SELECT
                COUNT(*) as total_studied,
                SUM(CASE WHEN sr.is_correct THEN 1 ELSE 0 END) as correct_count,
                COUNT(DISTINCT sr.question_id) as unique_questions
            FROM study_records sr
            JOIN questions q ON sr.question_id = q.id
            WHERE q.question_set_id = ?
        """, (set_id,))
    else:
        cursor.execute("""
            SELECT
                COUNT(*) as total_studied,
                SUM(CASE WHEN sr.is_correct THEN 1 ELSE 0 END) as correct_count,
                COUNT(DISTINCT sr.question_id) as unique_questions
            FROM study_records sr
        """)

    stats = cursor.fetchone()
    conn.close()

    if stats:
        stats = dict(stats)
        stats['accuracy'] = round(stats['correct_count'] / stats['total_studied'] * 100, 1) if stats['total_studied'] > 0 else 0
        return stats
    return {'total_studied': 0, 'correct_count': 0, 'unique_questions': 0, 'accuracy': 0}


# ========== 间隔重复 ==========

def get_due_questions(set_id=None, limit=20):
    """获取需要复习的题目"""
    conn = get_connection()
    cursor = conn.cursor()

    today = datetime.now().strftime('%Y-%m-%d')

    if set_id:
        cursor.execute("""
            SELECT q.*, sr.ease_factor, sr.interval_days, sr.repetitions, sr.next_review
            FROM questions q
            JOIN spaced_repetition sr ON q.id = sr.question_id
            WHERE q.question_set_id = ? AND sr.next_review <= ?
            ORDER BY sr.next_review ASC
            LIMIT ?
        """, (set_id, today, limit))
    else:
        cursor.execute("""
            SELECT q.*, sr.ease_factor, sr.interval_days, sr.repetitions, sr.next_review
            FROM questions q
            JOIN spaced_repetition sr ON q.id = sr.question_id
            WHERE sr.next_review <= ?
            ORDER BY sr.next_review ASC
            LIMIT ?
        """, (today, limit))

    questions = cursor.fetchall()
    conn.close()

    result = []
    for q in questions:
        q_dict = dict(q)
        if q_dict['options']:
            q_dict['options'] = json.loads(q_dict['options'])
        result.append(q_dict)

    return result


def update_spaced_repetition(question_id, quality):
    """
    更新间隔重复参数（SM-2算法）
    quality: 0-5，其中：
    0 - 完全不记得
    1 - 错误，但看到答案后记起
    2 - 错误，但答案很熟悉
    3 - 正确，但很费力
    4 - 正确，略有犹豫
    5 - 完美回忆
    """
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM spaced_repetition WHERE question_id = ?", (question_id,))
    sr = cursor.fetchone()

    if not sr:
        conn.close()
        return

    sr = dict(sr)
    ease_factor = sr['ease_factor']
    interval = sr['interval_days']
    repetitions = sr['repetitions']

    # SM-2算法
    if quality >= 3:  # 正确
        if repetitions == 0:
            interval = 1
        elif repetitions == 1:
            interval = 6
        else:
            interval = round(interval * ease_factor)

        repetitions += 1
    else:  # 错误
        repetitions = 0
        interval = 1

    # 更新ease_factor
    ease_factor = ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    if ease_factor < 1.3:
        ease_factor = 1.3

    next_review = (datetime.now() + timedelta(days=interval)).strftime('%Y-%m-%d')
    last_review = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    cursor.execute("""
        UPDATE spaced_repetition
        SET ease_factor = ?, interval_days = ?, repetitions = ?, next_review = ?, last_review = ?
        WHERE question_id = ?
    """, (ease_factor, interval, repetitions, next_review, last_review, question_id))

    conn.commit()
    conn.close()


def get_review_stats():
    """获取复习统计"""
    conn = get_connection()
    cursor = conn.cursor()

    today = datetime.now().strftime('%Y-%m-%d')

    # 今日待复习
    cursor.execute("SELECT COUNT(*) as count FROM spaced_repetition WHERE next_review <= ?", (today,))
    due_count = cursor.fetchone()['count']

    # 本周已复习
    week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
    cursor.execute("""
        SELECT COUNT(*) as count FROM study_records
        WHERE study_time >= ?
    """, (week_ago,))
    week_studied = cursor.fetchone()['count']

    # 连续学习天数
    cursor.execute("""
        SELECT DISTINCT DATE(study_time) as study_date
        FROM study_records
        ORDER BY study_date DESC
    """)
    dates = cursor.fetchall()

    streak = 0
    current_date = datetime.now().date()
    for d in dates:
        study_date = datetime.strptime(d['study_date'], '%Y-%m-%d').date()
        if study_date == current_date or study_date == current_date - timedelta(days=streak):
            streak += 1
            current_date = study_date
        else:
            break

    conn.close()

    return {
        'due_count': due_count,
        'week_studied': week_studied,
        'streak': streak
    }


# 初始化
if __name__ == "__main__":
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    init_db()
    print("Database initialized successfully!")
