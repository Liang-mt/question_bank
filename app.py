"""
题库生成软件 - Flask应用主程序
支持导入Word/PDF文件，AI生成题目，刷题和复习功能
"""
import os
import json
from datetime import datetime
from pathlib import Path
from flask import (Flask, render_template, request, redirect, url_for,
                   flash, jsonify, session)
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

import database as db
import file_parser
import question_generator

load_dotenv()

# 创建Flask应用
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

# 配置
UPLOAD_FOLDER = Path(__file__).parent / 'uploads'
ALLOWED_EXTENSIONS = {'docx', 'pdf', 'txt', 'md'}
MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50MB

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

# 确保目录存在
UPLOAD_FOLDER.mkdir(exist_ok=True)
(Path(__file__).parent / 'data').mkdir(exist_ok=True)

# 初始化数据库
db.init_db()


def cleanup_uploads():
    """清理上传文件夹中的临时文件"""
    import glob
    try:
        files = glob.glob(str(UPLOAD_FOLDER / '*'))
        for f in files:
            try:
                Path(f).unlink()
                print(f"[DEBUG] 已清理: {f}")
            except:
                pass
        print(f"[DEBUG] 清理完成，共清理 {len(files)} 个文件")
    except Exception as e:
        print(f"[DEBUG] 清理失败: {e}")


# 启动时清理旧文件
cleanup_uploads()


def allowed_file(filename):
    """检查文件类型是否允许"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ========== 页面路由 ==========

@app.route('/')
def index():
    """首页 - 显示题库列表和统计"""
    question_sets = db.get_question_sets()
    review_stats = db.get_review_stats()
    overall_stats = db.get_study_stats()

    return render_template('index.html',
                           question_sets=question_sets,
                           review_stats=review_stats,
                           overall_stats=overall_stats)


@app.route('/upload', methods=['GET', 'POST'])
def upload():
    """上传文件页面"""
    if request.method == 'POST':
        # 获取所有上传的文件
        files = request.files.getlist('files')

        # 过滤有效文件
        valid_files = []
        for file in files:
            if file.filename and file.filename != '':
                if allowed_file(file.filename):
                    valid_files.append(file)
                else:
                    flash(f'跳过不支持的文件: {file.filename}', 'warning')

        if not valid_files:
            flash('没有选择有效的文件，请上传 Word、PDF、TXT 或 Markdown 文件', 'error')
            return redirect(request.url)

        try:
            # 合并所有文件内容
            all_contents = []
            file_names = []
            doc_ids = []

            for file in valid_files:
                # 生成安全的文件名（保留原始文件名用于显示）
                original_filename = file.filename
                file_names.append(original_filename)

                # 生成存储文件名
                ext = Path(original_filename).suffix
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f_')
                safe_name = timestamp + ''.join(c for c in original_filename if c.isalnum() or c in '._- ') + ext
                file_path = UPLOAD_FOLDER / safe_name
                file.save(file_path)
                print(f"[DEBUG] 文件已保存: {file_path}")

                # 解析文件
                file_data = file_parser.parse_file(file_path)
                content = file_data['content']
                all_contents.append(content)
                print(f"[DEBUG] 文件解析成功: {original_filename}, 内容长度: {len(content)}")

                # 保存到数据库
                preview = file_data['preview']
                file_type = file_data['type']
                doc_id = db.add_document(original_filename, file_type, preview)
                doc_ids.append(doc_id)
                print(f"[DEBUG] 文档记录已保存: doc_id={doc_id}")

                # 删除临时文件（内容已保存到数据库）
                try:
                    file_path.unlink()
                    print(f"[DEBUG] 已删除临时文件: {file_path}")
                except Exception as e:
                    print(f"[DEBUG] 删除临时文件失败: {e}")

            # 合并所有内容
            combined_content = "\n\n=== 文件分隔 ===\n\n".join(all_contents)
            print(f"[DEBUG] 合并内容长度: {len(combined_content)}")

            # 获取生成选项
            num_questions = int(request.form.get('num_questions', 10))
            difficulty = int(request.form.get('difficulty', 3))
            question_types = request.form.getlist('question_types')
            auto_config_str = request.form.get('auto_config', '')
            print(f"[DEBUG] 参数: num_questions={num_questions}, difficulty={difficulty}, question_types={question_types}")
            print(f"[DEBUG] 自动配置: {auto_config_str}")

            # 解析自动配置
            auto_config = None
            if auto_config_str:
                try:
                    import json
                    auto_config = json.loads(auto_config_str)
                    print(f"[DEBUG] 解析自动配置成功: {auto_config}")
                except:
                    pass

            if not question_types:
                question_types = ['choice', 'fill', 'judge', 'short_answer']

            # 生成题目
            flash('正在生成题目，请稍候...', 'info')
            print("[DEBUG] 开始生成题目...")

            # 根据是否有自动配置选择生成方式
            if auto_config and auto_config.get('total', 0) > 0:
                # 使用智能配置，按题型分别生成
                questions = question_generator.generate_questions_by_config(
                    combined_content, auto_config, difficulty
                )
            else:
                # 使用传统方式生成
                questions = question_generator.generate_questions(
                    combined_content, question_types, num_questions, difficulty
                )
            print(f"[DEBUG] 成功生成 {len(questions)} 道题目")

            if not questions:
                flash('未能生成题目，请检查文件内容', 'error')
                return redirect(url_for('upload'))

            # 创建题库
            title = request.form.get('title', '')
            if not title:
                if len(file_names) == 1:
                    title = Path(file_names[0]).stem
                else:
                    title = f"题库_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            print(f"[DEBUG] 题库标题: {title}")

            # 使用第一个文档ID关联题库
            description = f"从 {', '.join(file_names)} 生成" if len(file_names) <= 3 else f"从 {len(file_names)} 个文件生成"
            set_id = db.create_question_set(doc_ids[0], title, description)
            print(f"[DEBUG] 题库ID: {set_id}")

            # 保存题目
            print("[DEBUG] 保存题目到数据库...")
            db.add_questions_batch(set_id, questions)
            print(f"[DEBUG] 题目保存完成")

            flash(f'成功从 {len(valid_files)} 个文件生成 {len(questions)} 道题目！', 'success')
            return redirect(url_for('question_set_detail', set_id=set_id))

        except Exception as e:
            import traceback
            print(f"[DEBUG] 处理文件时出错: {e}")
            traceback.print_exc()
            flash(f'处理文件时出错: {str(e)}', 'error')
            return redirect(request.url)

    return render_template('upload.html')


@app.route('/question_set/<int:set_id>')
def question_set_detail(set_id):
    """题库详情页"""
    question_set = db.get_question_set(set_id)
    if not question_set:
        flash('题库不存在', 'error')
        return redirect(url_for('index'))

    questions = db.get_questions(set_id)
    stats = db.get_study_stats(set_id)

    return render_template('question_set.html',
                           question_set=question_set,
                           questions=questions,
                           stats=stats)


@app.route('/export/<int:set_id>/<format>')
def export_question_set(set_id, format):
    """导出题库"""
    print(f"[DEBUG] 开始导出: set_id={set_id}, format={format}")

    question_set = db.get_question_set(set_id)
    if not question_set:
        flash('题库不存在', 'error')
        return redirect(url_for('index'))

    questions = db.get_questions(set_id)
    title = question_set['title']
    print(f"[DEBUG] 获取到 {len(questions)} 道题目，标题: {title}")

    type_names = {
        'choice': '选择题',
        'multi_choice': '多选题',
        'fill': '填空题',
        'judge': '判断题',
        'short_answer': '简答题'
    }

    if format == 'markdown':
        print(f"[DEBUG] 生成Markdown...")
        content = generate_markdown(title, questions)
        print(f"[DEBUG] Markdown生成完成，长度: {len(content)}")
        # URL编码文件名以支持中文
        from urllib.parse import quote
        encoded_filename = quote(f'{title}.md')
        response = app.response_class(
            content,
            mimetype='text/markdown; charset=utf-8',
            headers={'Content-Disposition': f"attachment; filename*=UTF-8''{encoded_filename}"}
        )
        return response

    elif format == 'word':
        try:
            from docx import Document
            import io

            doc = Document()

            # 设置标题
            doc.add_heading(title, 0)
            doc.add_paragraph(f'题目总数：{len(questions)} 道')
            doc.add_paragraph('---')

            # 添加题目
            for i, q in enumerate(questions, 1):
                q_type = type_names.get(q['question_type'], q['question_type'])

                # 题目内容
                p = doc.add_paragraph()
                run = p.add_run(f"{i}. [{q_type}] {q['question_text']}")
                run.bold = True

                # 选项（选择题）
                if q.get('options') and q['question_type'] in ['choice', 'multi_choice', 'judge']:
                    for opt in q['options']:
                        doc.add_paragraph(f"  {opt}", style='List Bullet')

                # 答案
                p = doc.add_paragraph()
                run = p.add_run(f"答案：{q['correct_answer']}")
                run.font.color.rgb = None  # 默认颜色

                if q.get('explanation'):
                    doc.add_paragraph(f"解析：{q['explanation']}")

                if i < len(questions):
                    doc.add_paragraph("---")

            # 保存到内存
            buffer = io.BytesIO()
            doc.save(buffer)
            buffer.seek(0)

            from urllib.parse import quote
            encoded_filename = quote(f'{title}.docx')
            return app.response_class(
                buffer.getvalue(),
                mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                headers={'Content-Disposition': f"attachment; filename*=UTF-8''{encoded_filename}"}
            )
        except Exception as e:
            print(f"[DEBUG] 导出Word失败: {e}")
            flash(f'导出Word失败: {str(e)}', 'error')
            return redirect(url_for('question_set_detail', set_id=set_id))

    elif format == 'pdf':
        # 使用简单的文本方式导出PDF
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            import io

            buffer = io.BytesIO()
            c = canvas.Canvas(buffer, pagesize=A4)
            width, height = A4

            # 注册中文字体
            font_name = 'Helvetica'
            try:
                pdfmetrics.registerFont(TTFont('SimHei', 'C:/Windows/Fonts/simhei.ttf'))
                font_name = 'SimHei'
            except:
                try:
                    pdfmetrics.registerFont(TTFont('SimSun', 'C:/Windows/Fonts/simsun.ttc'))
                    font_name = 'SimSun'
                except:
                    pass

            # 标题
            c.setFont(font_name, 16)
            c.drawCentredString(width/2, height - 40, title)

            c.setFont(font_name, 10)
            c.drawCentredString(width/2, height - 60, f'题目总数：{len(questions)} 道')

            y = height - 90

            for i, q in enumerate(questions, 1):
                # 检查换页
                if y < 80:
                    c.showPage()
                    c.setFont(font_name, 10)
                    y = height - 40

                q_type = type_names.get(q['question_type'], q['question_type'])

                # 题目
                q_text = f"{i}. [{q_type}] {q['question_text']}"
                # 简单换行
                while len(q_text) > 0:
                    line = q_text[:50]
                    q_text = q_text[50:]
                    c.drawString(40, y, line)
                    y -= 15

                # 选项
                if q.get('options') and q['question_type'] in ['choice', 'multi_choice', 'judge']:
                    for opt in q['options']:
                        if y < 80:
                            c.showPage()
                            c.setFont(font_name, 10)
                            y = height - 40
                        c.drawString(60, y, opt[:60])
                        y -= 14

                # 答案
                if y < 80:
                    c.showPage()
                    c.setFont(font_name, 10)
                    y = height - 40
                c.drawString(40, y, f"答案：{q['correct_answer'][:50]}")
                y -= 20

            c.save()
            buffer.seek(0)

            from urllib.parse import quote
            encoded_filename = quote(f'{title}.pdf')
            return app.response_class(
                buffer.getvalue(),
                mimetype='application/pdf',
                headers={'Content-Disposition': f"attachment; filename*=UTF-8''{encoded_filename}"}
            )
        except Exception as e:
            print(f"[DEBUG] 导出PDF失败: {e}")
            flash(f'导出PDF失败: {str(e)}', 'error')
            return redirect(url_for('question_set_detail', set_id=set_id))

    else:
        flash('不支持的导出格式', 'error')
        return redirect(url_for('question_set_detail', set_id=set_id))


def generate_markdown(title, questions):
    """生成Markdown格式的复习资料"""
    type_names = {
        'choice': '选择题',
        'multi_choice': '多选题',
        'fill': '填空题',
        'judge': '判断题',
        'short_answer': '简答题'
    }

    lines = []
    lines.append(f"# {title}")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"题目总数：{len(questions)} 道")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 按题型分组
    questions_by_type = {}
    for q in questions:
        q_type = q['question_type']
        if q_type not in questions_by_type:
            questions_by_type[q_type] = []
        questions_by_type[q_type].append(q)

    # 生成各题型
    for q_type, qs in questions_by_type.items():
        type_name = type_names.get(q_type, q_type)
        lines.append(f"## {type_name}（共{len(qs)}题）")
        lines.append("")

        for i, q in enumerate(qs, 1):
            lines.append(f"**{i}. {q['question_text']}**")
            lines.append("")

            # 选项
            if q.get('options') and q_type in ['choice', 'multi_choice', 'judge']:
                for opt in q['options']:
                    lines.append(f"- {opt}")
                lines.append("")

            # 答案
            lines.append(f"> **答案：** {q['correct_answer']}")
            if q.get('explanation'):
                lines.append(f"> **解析：** {q['explanation']}")
            lines.append("")
            lines.append("---")
            lines.append("")

    return "\n".join(lines)


@app.route('/practice/<int:set_id>')
def practice(set_id):
    """刷题模式"""
    question_set = db.get_question_set(set_id)
    if not question_set:
        flash('题库不存在', 'error')
        return redirect(url_for('index'))

    # 获取题目顺序
    mode = request.args.get('mode', 'sequential')  # sequential, random, wrong, quick
    questions = db.get_questions(set_id)

    if mode == 'wrong':
        # 只做错题
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT q.id
            FROM questions q
            JOIN study_records sr ON q.id = sr.question_id
            WHERE q.question_set_id = ? AND sr.is_correct = 0
            ORDER BY sr.study_time DESC
        """, (set_id,))
        wrong_ids = [row['id'] for row in cursor.fetchall()]
        conn.close()
        questions = [q for q in questions if q['id'] in wrong_ids]

    if not questions:
        flash('没有可练习的题目', 'warning')
        return redirect(url_for('question_set_detail', set_id=set_id))

    if mode == 'random':
        import random
        random.shuffle(questions)

    # 存储题目顺序到session
    session['practice_questions'] = [q['id'] for q in questions]
    session['practice_index'] = 0
    session['practice_set_id'] = set_id
    session['practice_mode'] = mode

    return redirect(url_for('practice_question', set_id=set_id, qid=questions[0]['id']))


@app.route('/practice/<int:set_id>/question/<int:qid>', methods=['GET', 'POST'])
def practice_question(set_id, qid):
    """单题练习页面"""
    question_set = db.get_question_set(set_id)
    if not question_set:
        flash('题库不存在', 'error')
        return redirect(url_for('index'))

    question = db.get_question(qid)
    if not question:
        flash('题目不存在', 'error')
        return redirect(url_for('index'))

    # 获取题目列表
    question_ids = session.get('practice_questions', [])
    current_index = question_ids.index(qid) if qid in question_ids else 0

    # 处理提交答案
    if request.method == 'POST':
        user_answer = request.form.get('answer', '').strip()
        is_correct = check_answer(question, user_answer)

        # 记录学习
        db.record_study(qid, is_correct)

        # 更新间隔重复
        quality = 5 if is_correct else 1
        db.update_spaced_repetition(qid, quality)

        # 获取下一题
        next_index = current_index + 1
        if next_index < len(question_ids):
            next_qid = question_ids[next_index]
            session['practice_index'] = next_index
            return jsonify({
                'correct': is_correct,
                'correct_answer': question['correct_answer'],
                'explanation': question.get('explanation', ''),
                'next_url': url_for('practice_question', set_id=set_id, qid=next_qid)
            })
        else:
            # 练习完成
            stats = db.get_study_stats(set_id)
            return jsonify({
                'correct': is_correct,
                'correct_answer': question['correct_answer'],
                'explanation': question.get('explanation', ''),
                'completed': True,
                'stats': stats
            })

    mode = session.get('practice_mode', 'sequential')

    return render_template('practice.html',
                           question_set=question_set,
                           question=question,
                           current=current_index + 1,
                           total=len(question_ids),
                           mode=mode)


@app.route('/exam/<int:set_id>')
def exam(set_id):
    """考试模式 - 选择后自动跳转，交卷后显示结果"""
    question_set = db.get_question_set(set_id)
    if not question_set:
        flash('题库不存在', 'error')
        return redirect(url_for('index'))

    questions = db.get_questions(set_id)
    if not questions:
        flash('没有可练习的题目', 'warning')
        return redirect(url_for('question_set_detail', set_id=set_id))

    # 存储题目到session
    session['exam_questions'] = [q['id'] for q in questions]
    session['exam_set_id'] = set_id

    return render_template('exam.html',
                           question_set=question_set,
                           questions=questions)


@app.route('/exam/<int:set_id>/submit', methods=['POST'])
def exam_submit(set_id):
    """考试模式 - 提交答案"""
    data = request.get_json()
    answers = data.get('answers', {})  # {question_id: answer}

    questions = db.get_questions(set_id)
    results = []
    correct_count = 0

    for q in questions:
        qid = str(q['id'])
        user_answer = answers.get(qid, '')
        is_correct = check_answer(q, user_answer)

        # 记录学习
        db.record_study(q['id'], is_correct)
        quality = 5 if is_correct else 1
        db.update_spaced_repetition(q['id'], quality)

        if is_correct:
            correct_count += 1

        results.append({
            'id': q['id'],
            'question_type': q['question_type'],
            'question_text': q['question_text'],
            'options': q.get('options'),
            'user_answer': user_answer,
            'correct_answer': q['correct_answer'],
            'explanation': q.get('explanation', ''),
            'is_correct': is_correct
        })

    total = len(questions)
    accuracy = round(correct_count / total * 100, 1) if total > 0 else 0

    return jsonify({
        'success': True,
        'results': results,
        'stats': {
            'total': total,
            'correct': correct_count,
            'wrong': total - correct_count,
            'accuracy': accuracy
        }
    })


@app.route('/review')
@app.route('/review/<int:set_id>')
def review(set_id=None):
    """复习模式 - 基于间隔重复"""
    due_questions = db.get_due_questions(set_id, limit=20)

    if not due_questions:
        flash('暂无需要复习的题目', 'info')
        return redirect(url_for('index'))

    # 存储到session
    session['review_questions'] = [q['id'] for q in due_questions]
    session['review_index'] = 0

    return redirect(url_for('review_question', qid=due_questions[0]['id']))


@app.route('/review/question/<int:qid>', methods=['GET', 'POST'])
def review_question(qid):
    """复习单题页面"""
    question = db.get_question(qid)
    if not question:
        flash('题目不存在', 'error')
        return redirect(url_for('index'))

    question_ids = session.get('review_questions', [])
    current_index = question_ids.index(qid) if qid in question_ids else 0

    if request.method == 'POST':
        user_answer = request.form.get('answer', '').strip()
        quality = int(request.form.get('quality', 3))

        is_correct = quality >= 3
        db.record_study(qid, is_correct)
        db.update_spaced_repetition(qid, quality)

        next_index = current_index + 1
        if next_index < len(question_ids):
            next_qid = question_ids[next_index]
            session['review_index'] = next_index
            return jsonify({
                'correct': is_correct,
                'correct_answer': question['correct_answer'],
                'explanation': question.get('explanation', ''),
                'next_url': url_for('review_question', qid=next_qid)
            })
        else:
            return jsonify({
                'correct': is_correct,
                'correct_answer': question['correct_answer'],
                'explanation': question.get('explanation', ''),
                'completed': True
            })

    return render_template('review.html',
                           question=question,
                           current=current_index + 1,
                           total=len(question_ids))


@app.route('/stats')
def stats():
    """统计页面"""
    question_sets = db.get_question_sets()
    overall_stats = db.get_study_stats()
    review_stats = db.get_review_stats()

    # 每个题库的统计
    set_stats = []
    for qs in question_sets:
        s = db.get_study_stats(qs['id'])
        s['set_name'] = qs['title']
        s['set_id'] = qs['id']
        set_stats.append(s)

    return render_template('stats.html',
                           overall_stats=overall_stats,
                           review_stats=review_stats,
                           set_stats=set_stats)


# ========== API路由 ==========

@app.route('/api/check_answer', methods=['POST'])
def api_check_answer():
    """API: 检查答案"""
    data = request.get_json()
    question_id = data.get('question_id')
    user_answer = data.get('answer', '').strip()

    question = db.get_question(question_id)
    if not question:
        return jsonify({'error': '题目不存在'}), 404

    is_correct = check_answer(question, user_answer)

    # 记录学习
    db.record_study(question_id, is_correct)
    quality = 5 if is_correct else 1
    db.update_spaced_repetition(question_id, quality)

    return jsonify({
        'correct': is_correct,
        'correct_answer': question['correct_answer'],
        'explanation': question.get('explanation', '')
    })


@app.route('/api/delete_set/<int:set_id>', methods=['DELETE'])
def api_delete_set(set_id):
    """API: 删除题库"""
    try:
        db.delete_question_set(set_id)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/rename_set/<int:set_id>', methods=['POST'])
def api_rename_set(set_id):
    """API: 重命名题库"""
    try:
        data = request.get_json()
        new_title = data.get('title', '').strip()
        if not new_title:
            return jsonify({'error': '名称不能为空'}), 400
        db.update_question_set_name(set_id, new_title)
        return jsonify({'success': True, 'new_title': new_title})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stats')
def api_stats():
    """API: 获取统计数据"""
    overall = db.get_study_stats()
    review = db.get_review_stats()
    return jsonify({
        'overall': overall,
        'review': review
    })


@app.route('/api/question_set/<int:set_id>/questions')
def api_get_questions(set_id):
    """API: 获取题库所有题目（用于导航和预览）"""
    try:
        questions = db.get_questions(set_id)
        # 返回完整数据
        result = []
        for q in questions:
            result.append({
                'id': q['id'],
                'question_type': q['question_type'],
                'question_text': q['question_text'],
                'options': q.get('options'),
                'correct_answer': q['correct_answer'],
                'difficulty': q.get('difficulty', 3)
            })
        return jsonify({'questions': result})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/question/<int:qid>')
def api_get_question(qid):
    """API: 获取单个题目详情"""
    try:
        question = db.get_question(qid)
        if not question:
            return jsonify({'error': '题目不存在'}), 404
        return jsonify({'question': question})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/question_set/<int:set_id>/progress')
def api_get_progress(set_id):
    """API: 获取题库学习进度"""
    try:
        questions = db.get_questions(set_id)
        question_ids = [q['id'] for q in questions]

        # 查询已做的题目
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT question_id, is_correct
            FROM study_records
            WHERE question_id IN ({})
        """.format(','.join('?' * len(question_ids))), question_ids)

        progress = {}
        for row in cursor.fetchall():
            progress[row['question_id']] = row['is_correct']
        conn.close()

        return jsonify({
            'progress': progress,
            'total': len(question_ids)
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/question_set/<int:set_id>/reset', methods=['POST'])
def api_reset_progress(set_id):
    """API: 重置题库学习进度"""
    try:
        questions = db.get_questions(set_id)
        question_ids = [q['id'] for q in questions]

        conn = db.get_connection()
        cursor = conn.cursor()

        # 删除学习记录
        cursor.execute("""
            DELETE FROM study_records
            WHERE question_id IN ({})
        """.format(','.join('?' * len(question_ids))), question_ids)

        # 重置间隔重复
        cursor.execute("""
            DELETE FROM spaced_repetition
            WHERE question_id IN ({})
        """.format(','.join('?' * len(question_ids))), question_ids)

        # 重新初始化间隔重复
        for qid in question_ids:
            cursor.execute("""
                INSERT OR IGNORE INTO spaced_repetition (question_id, next_review)
                VALUES (?, DATE('now'))
            """, (qid,))

        conn.commit()
        conn.close()

        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/analyze', methods=['POST'])
def api_analyze():
    """API: 分析文件内容"""
    try:
        # 获取上传的文件
        files = request.files.getlist('files')
        if not files:
            return jsonify({'error': '没有上传文件'}), 400

        # 合并所有文件内容
        all_contents = []
        file_names = []
        UPLOAD_FOLDER.mkdir(exist_ok=True)

        for file in files:
            if file.filename and file.filename != '':
                original_filename = file.filename
                file_names.append(original_filename)

                # 生成存储文件名
                ext = Path(original_filename).suffix
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f_')
                safe_name = timestamp + ''.join(c for c in original_filename if c.isalnum() or c in '._- ') + ext
                file_path = UPLOAD_FOLDER / safe_name
                file.save(file_path)

                # 解析文件
                file_data = file_parser.parse_file(file_path)
                all_contents.append(file_data['content'])

        if not all_contents:
            return jsonify({'error': '没有成功解析的文件'}), 400

        # 合并内容
        combined_content = "\n\n=== 文件分隔 ===\n\n".join(all_contents)

        # 分析内容
        print(f"[DEBUG] 开始分析内容，长度: {len(combined_content)}")
        analysis = question_generator.analyze_content(combined_content)
        print(f"[DEBUG] 分析完成: {analysis.get('content_type')}")

        # 添加文件名信息
        analysis['file_names'] = file_names

        return jsonify(analysis)

    except Exception as e:
        import traceback
        print(f"[DEBUG] 分析出错: {e}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ========== 辅助函数 ==========

def check_answer(question, user_answer):
    """检查答案是否正确"""
    correct = question['correct_answer'].strip()
    user = user_answer.strip()

    q_type = question['question_type']

    if q_type == 'choice':
        # 选择题比较字母
        return user.upper() == correct.upper()

    elif q_type == 'judge':
        # 判断题
        return user == correct

    elif q_type == 'fill':
        # 填空题 - 忽略大小写和空格
        return user.lower().replace(' ', '') == correct.lower().replace(' ', '')

    elif q_type == 'short_answer':
        # 简答题 - 关键词匹配
        correct_keywords = set(correct.replace('。', '').replace('，', '').split())
        user_keywords = set(user.replace('。', '').replace('，', '').split())
        if not correct_keywords:
            return False
        match_ratio = len(correct_keywords & user_keywords) / len(correct_keywords)
        return match_ratio >= 0.5

    return False


# ========== 模板过滤器 ==========

@app.template_filter('format_date')
def format_date(value):
    """格式化日期"""
    if isinstance(value, str):
        try:
            dt = datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
            return dt.strftime('%Y-%m-%d %H:%M')
        except:
            return value
    return value


@app.template_filter('time_ago')
def time_ago(value):
    """相对时间"""
    if isinstance(value, str):
        try:
            dt = datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
        except:
            try:
                dt = datetime.strptime(value, '%Y-%m-%d')
            except:
                return value
    else:
        dt = value

    now = datetime.now()
    diff = now - dt

    if diff.days > 30:
        return f"{diff.days // 30}个月前"
    elif diff.days > 0:
        return f"{diff.days}天前"
    elif diff.seconds > 3600:
        return f"{diff.seconds // 3600}小时前"
    elif diff.seconds > 60:
        return f"{diff.seconds // 60}分钟前"
    else:
        return "刚刚"


# ========== 错误处理 ==========

@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', code=404, message="页面未找到"), 404


@app.errorhandler(500)
def server_error(e):
    return render_template('error.html', code=500, message="服务器错误"), 500


# ========== 启动 ==========

def create_app():
    """创建并配置Flask应用（供桌面端调用）"""
    question_generator.init_client()
    return app


if __name__ == '__main__':
    # 初始化OpenAI客户端
    question_generator.init_client()

    print("=" * 50)
    print("题库生成软件启动中...")
    print("=" * 50)
    print(f"访问地址: http://localhost:5000")
    print(f"上传目录: {UPLOAD_FOLDER}")
    print("=" * 50)

    app.run(debug=True, host='0.0.0.0', port=5000)
