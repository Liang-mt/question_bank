"""
题目生成模块 - 使用AI从文本内容生成题目
支持多种题型：选择题、填空题、判断题、简答题
"""
import json
import os
import re
import random

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# 初始化OpenAI客户端
client = None


def init_client():
    """初始化OpenAI客户端"""
    global client

    if OpenAI is None:
        return False

    api_key = os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("OPENAI_BASE_URL")

    if api_key:
        if base_url:
            client = OpenAI(api_key=api_key, base_url=base_url)
        else:
            client = OpenAI(api_key=api_key)
        return True
    return False


def analyze_content(text):
    """
    分析文件内容，判断是试卷还是知识点文档
    """
    # 如果没有API密钥，使用规则分析
    if not client:
        if not init_client():
            return analyze_content_rule_based(text)

    try:
        return analyze_content_ai(text)
    except Exception as e:
        print(f"AI分析失败，使用规则方法: {e}")
        return analyze_content_rule_based(text)


def analyze_content_ai(text):
    """使用AI分析内容"""
    prompt = f"""请分析以下文本内容，判断它是"试卷"还是"知识点文档"。

判断标准：
- 试卷：包含明确的题目编号（如1.、2.、一、二等）、题型分类（如"单选题"、"多选题"、"判断题"等）、选项（A、B、C、D）
- 知识点文档：是知识介绍、教材内容、说明文档等，没有明确的题目结构

请严格按照以下JSON格式返回，不要有任何其他内容:

```json
{{
    "content_type": "exam 或 knowledge",
    "detected_questions": {{
        "choice": 0,
        "multi_choice": 0,
        "judge": 0,
        "fill": 0,
        "short_answer": 0
    }},
    "suggested_config": {{
        "total": 20,
        "choice": 8,
        "judge": 4,
        "fill": 4,
        "short_answer": 4
    }},
    "summary": "简短的内容摘要，50字以内"
}}
```

说明：
- 如果是试卷，detected_questions 填写检测到的各题型数量，suggested_config 可以忽略
- 如果是知识点文档，detected_questions 全部填0，suggested_config 填写推荐的题目分配
- 推荐题目总数根据内容长度合理设置（内容多可以多一些，内容少则少一些）

文本内容:
{text[:4000]}

请分析:"""

    model = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是一个教育内容分析专家，擅长判断文档类型和结构。请只返回JSON格式的分析结果，不要有其他内容。"},
            {"role": "user", "content": prompt}
        ],
        temperature=0.3,
        max_tokens=1000
    )

    content = response.choices[0].message.content

    # 提取JSON
    result = extract_json_from_text(content)
    if result:
        return result

    # 解析失败，使用规则分析
    return analyze_content_rule_based(text)


def extract_json_from_text(text):
    """从文本中提取JSON"""
    # 尝试直接解析
    try:
        return json.loads(text)
    except:
        pass

    # 尝试提取```json```中的内容
    json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except:
            pass

    # 尝试找到JSON对象
    obj_match = re.search(r'\{[\s\S]*\}', text)
    if obj_match:
        try:
            return json.loads(obj_match.group(0))
        except:
            pass

    return None


def analyze_content_rule_based(text):
    """基于规则的内容分析（不需要AI）"""
    # 检测试卷特征
    exam_patterns = [
        r'第?\s*[一二三四五六七八九十]+\s*[题部分]',
        r'[（(]\s*[一二三四五六七八九十]+\s*[)）]',
        r'\d+\s*[.、]\s*',
        r'单选[题择]',
        r'多选[题择]',
        r'判断[题]',
        r'填空[题]',
        r'简答[题]',
        r'[A-D]\s*[.、]',
        r'对错',
        r'正确错误',
    ]

    exam_score = 0
    for pattern in exam_patterns:
        matches = re.findall(pattern, text)
        exam_score += len(matches)

    # 检测各题型数量
    detected = {
        'choice': 0,
        'multi_choice': 0,
        'judge': 0,
        'fill': 0,
        'short_answer': 0
    }

    # 检测选择题选项
    choice_matches = re.findall(r'[A-D]\s*[.、]', text)
    if choice_matches:
        detected['choice'] = len(choice_matches) // 4

    # 检测判断题关键词
    judge_patterns = [r'对错', r'正确错误', r'√\s*×', r'○\s*×']
    for pattern in judge_patterns:
        judge_matches = re.findall(pattern, text)
        detected['judge'] += len(judge_matches)

    # 检测填空题
    fill_matches = re.findall(r'_{2,}|____', text)
    detected['fill'] = len(fill_matches)

    # 判断是否为试卷
    is_exam = exam_score > 10 or detected['choice'] > 3 or detected['judge'] > 3

    if is_exam:
        total_detected = sum(detected.values())
        if total_detected == 0:
            detected['choice'] = 20
            detected['judge'] = 10
            detected['fill'] = 5
            detected['short_answer'] = 3

        return {
            'content_type': 'exam',
            'detected_questions': detected,
            'suggested_config': {
                'total': sum(detected.values()),
                'choice': detected['choice'],
                'multi_choice': detected['multi_choice'],
                'judge': detected['judge'],
                'fill': detected['fill'],
                'short_answer': detected['short_answer']
            },
            'summary': '检测到试卷结构，已自动识别题目类型和数量'
        }
    else:
        # 知识点文档
        content_length = len(text)
        if content_length < 1000:
            total = 10
        elif content_length < 3000:
            total = 20
        elif content_length < 6000:
            total = 30
        else:
            total = 40

        choice_count = int(total * 0.4)
        judge_count = int(total * 0.2)
        fill_count = int(total * 0.2)
        short_answer_count = total - choice_count - judge_count - fill_count

        return {
            'content_type': 'knowledge',
            'detected_questions': detected,
            'suggested_config': {
                'total': total,
                'choice': choice_count,
                'judge': judge_count,
                'fill': fill_count,
                'short_answer': short_answer_count
            },
            'summary': f'知识点文档，内容约{content_length}字，推荐生成{total}道题'
        }


def generate_questions(text, question_types=None, num_questions=10, difficulty=3):
    """
    从文本生成题目
    """
    if question_types is None:
        question_types = ['choice', 'fill', 'judge', 'short_answer']

    # 如果没有API密钥，使用规则方法生成
    if not client:
        if not init_client():
            return generate_questions_rule_based(text, question_types, num_questions)

    try:
        return generate_questions_ai(text, question_types, num_questions, difficulty)
    except Exception as e:
        print(f"AI生成失败，使用规则方法: {e}")
        return generate_questions_rule_based(text, question_types, num_questions)


def generate_questions_by_config(text, config, difficulty=3):
    """
    根据配置生成指定数量的各类型题目
    """
    all_questions = []

    # 定义题型映射
    type_map = {
        'choice': '选择题',
        'multi_choice': '多选题',
        'judge': '判断题',
        'fill': '填空题',
        'short_answer': '简答题'
    }

    # 对每种题型分别生成
    for q_type, count in config.items():
        if q_type == 'total' or count <= 0:
            continue

        print(f"[DEBUG] 生成 {type_map.get(q_type, q_type)}: {count} 道")

        # 如果没有API密钥，使用规则方法
        if not client:
            if not init_client():
                questions = generate_questions_rule_based(text, [q_type], count)
                all_questions.extend(questions)
                print(f"[DEBUG] 规则方法生成 {len(questions)} 道 {type_map.get(q_type, q_type)}")
                continue

        try:
            # 分批生成，每批最多10道
            generated = 0
            max_retries = 3
            retries = 0

            while generated < count and retries < max_retries:
                batch_size = min(10, count - generated)
                print(f"[DEBUG] 生成批次: {q_type} 第{generated+1}-{generated+batch_size}道 (重试{retries})")

                questions = generate_questions_ai(text, [q_type], batch_size, difficulty)

                if questions and len(questions) > 0:
                    all_questions.extend(questions)
                    generated += len(questions)
                    retries = 0  # 重置重试计数
                    print(f"[DEBUG] 本批次生成 {len(questions)} 道")
                else:
                    retries += 1
                    print(f"[DEBUG] AI返回空，重试 {retries}/{max_retries}")

            # 如果AI生成不足，用规则方法补充
            if generated < count:
                remaining = count - generated
                print(f"[DEBUG] AI生成 {generated} 道，不足 {count} 道，用规则方法补充 {remaining} 道")
                rule_questions = generate_questions_rule_based(text, [q_type], remaining)
                all_questions.extend(rule_questions)
                generated += len(rule_questions)

            print(f"[DEBUG] 成功生成 {generated} 道 {type_map.get(q_type, q_type)}")
        except Exception as e:
            print(f"[DEBUG] AI生成 {q_type} 失败，使用规则方法: {e}")
            questions = generate_questions_rule_based(text, [q_type], count)
            all_questions.extend(questions)
            print(f"[DEBUG] 规则方法生成 {len(questions)} 道 {type_map.get(q_type, q_type)}")

    return all_questions


def generate_questions_ai(text, question_types, num_questions, difficulty):
    """使用AI生成题目"""

    type_names = {
        'choice': '选择题',
        'fill': '填空题',
        'judge': '判断题',
        'short_answer': '简答题'
    }

    type_desc = "、".join([type_names.get(t, t) for t in question_types])

    difficulty_desc = {
        1: "非常简单，适合初学者",
        2: "简单，基础知识",
        3: "中等难度",
        4: "较难，需要深入理解",
        5: "困难，需要综合分析"
    }

    # 构建题型示例
    examples = []
    if 'choice' in question_types:
        examples.append('''{
    "question_type": "choice",
    "question_text": "根据文本，以下哪个说法是正确的？",
    "options": ["A. 选项内容1", "B. 选项内容2", "C. 选项内容3", "D. 选项内容4"],
    "correct_answer": "A",
    "explanation": "解析为什么选A",
    "difficulty": 3
}''')
    if 'fill' in question_types:
        examples.append('''{
    "question_type": "fill",
    "question_text": "____是中国的首都",
    "options": null,
    "correct_answer": "北京",
    "explanation": "解析内容",
    "difficulty": 3
}''')
    if 'judge' in question_types:
        examples.append('''{
    "question_type": "judge",
    "question_text": "地球是圆的",
    "options": ["正确", "错误"],
    "correct_answer": "正确",
    "explanation": "解析内容",
    "difficulty": 3
}''')
    if 'short_answer' in question_types:
        examples.append('''{
    "question_type": "short_answer",
    "question_text": "请简述...",
    "options": null,
    "correct_answer": "参考答案内容",
    "explanation": "解析内容",
    "difficulty": 3
}''')

    example_str = ",\    ".join(examples)

    prompt = f"""你是一个专业的出题老师，请根据以下文本内容生成高质量的考试题目。

【重要要求】
1. 生成 {num_questions} 道题
2. 题型必须是: {type_desc}
3. 难度: {difficulty}级 ({difficulty_desc.get(difficulty, '中等难度')})
4. 题目必须基于文本内容，紧扣知识点
5. 每道题必须有正确答案和详细解析
6. 选择题的选项必须合理，有干扰性
7. 填空题的答案必须是文本中的关键词
8. 判断题必须明确对错

【输出格式】
请严格按照以下JSON数组格式返回，不要有任何其他文字:

[
{example_str}
]

【文本内容】
{text[:3500]}

请直接返回JSON数组:"""

    # 使用配置的模型
    model = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是专业出题老师，只返回JSON格式的题目数组，不要有任何其他文字。"},
            {"role": "user", "content": prompt}
        ],
        temperature=0.7,
        max_tokens=4000
    )

    content = response.choices[0].message.content
    print(f"[DEBUG] AI返回内容长度: {len(content)}")

    # 提取JSON
    questions = extract_json(content)

    # 验证和清理题目
    valid_questions = []
    for q in questions:
        if validate_question(q):
            valid_questions.append(q)

    print(f"[DEBUG] 有效题目数: {len(valid_questions)}")
    return valid_questions[:num_questions]


def extract_json(text):
    """从文本中提取JSON数组"""
    # 尝试直接解析
    try:
        result = json.loads(text)
        if isinstance(result, list):
            return result
    except:
        pass

    # 尝试提取```json```中的内容
    json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
    if json_match:
        try:
            result = json.loads(json_match.group(1))
            if isinstance(result, list):
                return result
        except:
            pass

    # 尝试找到JSON数组
    array_match = re.search(r'\[[\s\S]*\]', text)
    if array_match:
        try:
            result = json.loads(array_match.group(0))
            if isinstance(result, list):
                return result
        except:
            pass

    # 尝试修复常见JSON错误
    # 移除可能的尾随逗号
    cleaned = re.sub(r',\s*}', '}', text)
    cleaned = re.sub(r',\s*]', ']', cleaned)
    try:
        result = json.loads(cleaned)
        if isinstance(result, list):
            return result
    except:
        pass

    print(f"[DEBUG] JSON解析失败，原始内容: {text[:200]}...")
    return []


def validate_question(question):
    """验证题目格式"""
    if not isinstance(question, dict):
        return False

    required_fields = ['question_type', 'question_text', 'correct_answer']

    for field in required_fields:
        if field not in question:
            return False

    if not question['question_text'] or not question['correct_answer']:
        return False

    # 确保question_text是字符串
    if not isinstance(question['question_text'], str):
        return False

    # 确保correct_answer是字符串
    if not isinstance(question['correct_answer'], str):
        question['correct_answer'] = str(question['correct_answer'])

    # 选择题必须有选项
    if question['question_type'] == 'choice':
        if not question.get('options') or len(question['options']) < 2:
            return False
        # 确保选项格式正确
        if isinstance(question['options'], list):
            # 如果选项没有A/B/C/D前缀，添加上
            new_options = []
            for i, opt in enumerate(question['options']):
                if isinstance(opt, str) and not re.match(r'^[A-D][.、]', opt):
                    new_options.append(f"{chr(65+i)}. {opt}")
                else:
                    new_options.append(str(opt))
            question['options'] = new_options

    # 判断题选项
    if question['question_type'] == 'judge':
        if not question.get('options'):
            question['options'] = ["正确", "错误"]
        # 确保答案是"正确"或"错误"
        if question['correct_answer'] not in ['正确', '错误']:
            if '对' in question['correct_answer'] or '是' in question['correct_answer']:
                question['correct_answer'] = '正确'
            else:
                question['correct_answer'] = '错误'

    # 确保有explanation字段
    if 'explanation' not in question:
        question['explanation'] = ''

    # 确保有difficulty字段
    if 'difficulty' not in question:
        question['difficulty'] = 3

    return True


def generate_questions_rule_based(text, question_types, num_questions):
    """基于规则的题目生成（不需要AI）"""
    questions = []

    # 将文本分成句子
    sentences = re.split(r'[。！？\n]+', text)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 10]

    if not sentences:
        # 如果没有足够句子，用段落
        paragraphs = text.split('\n')
        sentences = [p.strip() for p in paragraphs if len(p.strip()) > 15]

    if not sentences:
        return []

    # 打乱顺序
    random.shuffle(sentences)

    for i in range(min(num_questions, len(sentences) * 2)):
        q_type = question_types[i % len(question_types)]
        sentence = sentences[i % len(sentences)]

        q = None
        if q_type == 'choice':
            q = generate_choice_question(sentence, sentences)
        elif q_type == 'fill':
            q = generate_fill_question(sentence)
        elif q_type == 'judge':
            q = generate_judge_question(sentence)
        elif q_type == 'short_answer':
            q = generate_short_answer_question(sentence)
        elif q_type == 'multi_choice':
            q = generate_multi_choice_question(sentence, sentences)

        if q:
            questions.append(q)
            if len(questions) >= num_questions:
                break

    return questions


def generate_choice_question(sentence, all_sentences):
    """生成选择题"""
    # 提取关键词（2-6个字的词）
    words = re.findall(r'[一-龥]{2,6}', sentence)
    if len(words) < 2:
        return None

    # 选择一个词作为答案
    answer_word = random.choice(words[1:]) if len(words) > 1 else words[0]

    # 生成干扰选项
    all_words = []
    for s in all_sentences:
        all_words.extend(re.findall(r'[一-龥]{2,6}', s))

    # 去重并排除答案
    distractors = list(set([w for w in all_words if w != answer_word and len(w) >= 2]))
    random.shuffle(distractors)

    # 生成4个选项
    options = [answer_word] + distractors[:3]
    while len(options) < 4:
        options.append(f"选项{len(options)+1}")

    random.shuffle(options)
    answer_index = options.index(answer_word)
    answer_letter = chr(65 + answer_index)  # A, B, C, D

    # 生成题目文本
    question_text = f"根据文本，以下哪个词语与'{answer_word}'相关？"

    return {
        'question_type': 'choice',
        'question_text': question_text,
        'options': [f"{chr(65+i)}. {opt}" for i, opt in enumerate(options)],
        'correct_answer': answer_letter,
        'explanation': f"原文提到：{sentence[:100]}...",
        'difficulty': 3
    }


def generate_multi_choice_question(sentence, all_sentences):
    """生成多选题"""
    words = re.findall(r'[一-龥]{2,6}', sentence)
    if len(words) < 3:
        return None

    # 选择2-3个词作为正确答案
    correct_count = random.randint(2, 3)
    correct_words = random.sample(words[:5], min(correct_count, len(words[:5])))

    # 生成干扰选项
    all_words = []
    for s in all_sentences:
        all_words.extend(re.findall(r'[一-龥]{2,6}', s))

    distractors = list(set([w for w in all_words if w not in correct_words]))
    random.shuffle(distractors)

    # 生成5-6个选项
    all_options = correct_words + distractors[:3]
    random.shuffle(all_options)

    # 生成正确答案字母
    correct_letters = []
    for i, opt in enumerate(all_options):
        if opt in correct_words:
            correct_letters.append(chr(65+i))
    correct_answer = "".join(sorted(correct_letters))

    return {
        'question_type': 'multi_choice',
        'question_text': f"根据文本，以下哪些说法是正确的？（多选）",
        'options': [f"{chr(65+i)}. {opt}" for i, opt in enumerate(all_options)],
        'correct_answer': correct_answer,
        'explanation': f"原文提到：{sentence[:100]}...",
        'difficulty': 4
    }


def generate_fill_question(sentence):
    """生成填空题"""
    # 提取关键词
    words = re.findall(r'[一-龥]{2,6}', sentence)
    if len(words) < 2:
        return None

    # 选择要挖空的词
    answer = random.choice(words)

    # 替换为空
    question_text = sentence.replace(answer, "____", 1)

    return {
        'question_type': 'fill',
        'question_text': question_text,
        'options': None,
        'correct_answer': answer,
        'explanation': f"原文为：{sentence}",
        'difficulty': 3
    }


def generate_judge_question(sentence):
    """生成判断题"""
    # 随机决定是原句还是修改后的句子
    is_original = random.random() > 0.5

    if is_original:
        question_text = sentence
        correct_answer = "正确"
    else:
        # 简单修改句子
        words = sentence.split()
        if len(words) >= 3:
            # 交换两个词
            i, j = random.sample(range(len(words)), 2)
            words[i], words[j] = words[j], words[i]
            question_text = "".join(words)
        else:
            question_text = sentence
        correct_answer = "错误"

    return {
        'question_type': 'judge',
        'question_text': f"判断：{question_text}",
        'options': ["正确", "错误"],
        'correct_answer': correct_answer,
        'explanation': f"原文为：{sentence}",
        'difficulty': 2
    }


def generate_short_answer_question(sentence):
    """生成简答题"""
    # 提取关键信息
    keywords = re.findall(r'[一-龥]{2,8}', sentence)
    if not keywords:
        return None

    # 生成问题
    question_templates = [
        f"请解释以下内容的含义：{sentence[:50]}...",
        f"根据文本，请简述{keywords[0]}的相关内容。",
        f"请说明文中关于{keywords[0]}的描述。",
    ]

    return {
        'question_type': 'short_answer',
        'question_text': random.choice(question_templates),
        'options': None,
        'correct_answer': sentence,
        'explanation': "参考原文理解",
        'difficulty': 4
    }
