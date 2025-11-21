import streamlit as st
import google.generativeai as genai
import json
import os
from gtts import gTTS
from io import BytesIO
import random
import time
import pdfplumber

# --- 配置 ---
st.set_page_config(
    page_title="K-Linguo AI - 韩语学习",
    page_icon="🇰🇷",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- 自定义 CSS (复刻颜色和样式) ---
st.markdown("""
<style>
    .beginner { background-color: #fef9c3; color: #854d0e; padding: 2px 4px; border-radius: 4px; border-bottom: 2px solid #facc15; cursor: help; }
    .intermediate { background-color: #dcfce7; color: #166534; padding: 2px 4px; border-radius: 4px; border-bottom: 2px solid #22c55e; cursor: help; }
    .advanced { background-color: #f3e8ff; color: #6b21a8; padding: 2px 4px; border-radius: 4px; border-bottom: 2px solid #a855f7; cursor: help; }
    .word-card { background-color: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 15px; margin-bottom: 10px; box-shadow: 0 2px 4px rgba(0,0,0,0.05); }
    .dark-theme .word-card { background-color: #1e293b; border-color: #334155; color: white; }
    
    /* 闪卡样式 */
    .flashcard-container {
        perspective: 1000px;
        width: 100%;
        height: 300px;
        cursor: pointer;
    }
    .flashcard {
        width: 100%;
        height: 100%;
        border-radius: 15px;
        box-shadow: 0 4px 8px rgba(0,0,0,0.1);
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
        text-align: center;
        padding: 20px;
        background: white;
        border: 2px solid #e2e8f0;
    }
</style>
""", unsafe_allow_html=True)

# --- Session State 初始化 ---
if 'vocab_list' not in st.session_state:
    st.session_state.vocab_list = []
if 'translator_result' not in st.session_state:
    st.session_state.translator_result = None
if 'article_result' not in st.session_state:
    st.session_state.article_result = None
if 'idol_result' not in st.session_state:
    st.session_state.idol_result = None
if 'flashcard_queue' not in st.session_state:
    st.session_state.flashcard_queue = []
if 'current_flashcard_index' not in st.session_state:
    st.session_state.current_flashcard_index = 0
if 'flashcard_flipped' not in st.session_state:
    st.session_state.flashcard_flipped = False

# --- 侧边栏设置 ---
with st.sidebar:
    st.title("⚙️ 设置")
    
    api_key = st.text_input("Google Gemini API Key", type="password")
    if api_key:
        genai.configure(api_key=api_key)
    else:
        st.warning("请输入 API Key 以使用 AI 功能")

    target_lang_code = st.selectbox(
        "目标语言 (用于解释和翻译)",
        ["zh", "en", "ja", "es", "fr"],
        format_func=lambda x: {"zh": "中文 (简体)", "en": "English", "ja": "日本語", "es": "Español", "fr": "Français"}[x]
    )
    target_lang_name = {"zh": "Chinese (Simplified)", "en": "English", "ja": "Japanese", "es": "Spanish", "fr": "French"}[target_lang_code]

    st.divider()
    st.info("生词本数据仅保存在当前会话中，刷新页面会丢失。")

# --- 辅助函数 ---

def get_audio_bytes(text, lang='ko'):
    """生成 TTS 音频"""
    try:
        tts = gTTS(text=text, lang=lang)
        fp = BytesIO()
        tts.write_to_fp(fp)
        fp.seek(0)
        return fp
    except Exception as e:
        st.error(f"语音生成失败: {e}")
        return None

def parse_gemini_json(text):
    """清理并解析 Gemini 返回的 JSON"""
    try:
        # 去除 markdown 代码块标记
        clean_text = text.replace("```json", "").replace("```", "").strip()
        return json.loads(clean_text)
    except json.JSONDecodeError:
        st.error("AI 返回的数据格式有误，请重试。")
        return None

def extract_text_from_file(uploaded_file):
    """处理文件上传"""
    if uploaded_file is None:
        return None
    
    if uploaded_file.type == "text/plain":
        return uploaded_file.getvalue().decode("utf-8")
    elif uploaded_file.type == "application/pdf":
        try:
            with pdfplumber.open(uploaded_file) as pdf:
                text = ""
                for page in pdf.pages:
                    text += page.extract_text() + "\n"
            return text
        except Exception as e:
            st.error(f"PDF 解析失败: {e}")
            return None
    return None

# --- AI 调用函数 ---

def analyze_text(text, politeness, dialect):
    model = genai.GenerativeModel('gemini-2.0-flash') # 使用更快的模型
    
    prompt = f"""
    你是一名专业的韩语 TOPIK 备考老师。
    
    任务:
    1. 如果输入不是韩语，将其翻译成韩语。
    2. 如果输入是韩语，根据以下要求重写/润色：
       - 敬语等级: {politeness}
       - 方言: {dialect} (如果是特定方言，请务必使用该方言特色的词汇和语尾)
    3. 输出最终的韩语文本。
    4. 提供目标语言 ({target_lang_name}) 的翻译。
    5. 对文本中的重点单词进行深度分析。
    
    对于每个单词，请提供以下 JSON 格式：
    {{
        "koreanText": "完整的韩语文本",
        "translation": "完整的翻译",
        "words": [
            {{
                "word": "文本中出现的形态",
                "original": "原型",
                "pronunciation": "发音",
                "hanja": "汉字词(如果没有则为null)",
                "pos": "词性",
                "level": "Beginner (TOPIK I) 或 Intermediate (TOPIK II 3-4) 或 Advanced (TOPIK II 5-6)",
                "meaning": "含义 ({target_lang_name})",
                "example": "韩语例句",
                "exampleTranslation": "例句翻译 ({target_lang_name})",
                "usageNote": "语法/变位/用法说明 ({target_lang_name})"
            }}
        ]
    }}
    
    输入文本:
    '''{text}'''
    """
    
    with st.spinner("正在分析..."):
        try:
            response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
            return parse_gemini_json(response.text)
        except Exception as e:
            st.error(f"API 请求失败: {e}")
            return None

def generate_article(topic):
    model = genai.GenerativeModel('gemini-2.0-flash')
    
    prompt = f"""
    扮演一名韩语写作导师。
    基于主题 '{topic}'，写一篇逻辑通顺、适合学习的韩语文章（约200字）。
    文章应包含初级、中级和高级词汇的混合。
    
    返回 JSON 格式:
    {{
        "koreanText": "完整的韩语文章",
        "translation": "文章翻译 ({target_lang_name})",
        "words": [ ...同上，分析文章中的重点单词... ]
    }}
    """
    with st.spinner("正在生成文章..."):
        try:
            response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
            return parse_gemini_json(response.text)
        except Exception as e:
            st.error(f"API 请求失败: {e}")
            return None

def get_idol_quote(idol_name, keyword):
    model = genai.GenerativeModel('gemini-2.0-flash')
    
    prompt = f"""
    用户输入: "{keyword}"
    爱豆名字: "{idol_name}"
    目标语言: {target_lang_name}
    
    任务:
    1. 识别用户输入的关键词或情感。
    2. 检索或生成一句符合 '{idol_name}' 风格的韩语语录，与用户输入相关。
    3. 解释语境。
    
    返回 JSON 格式:
    {{
        "idolName": "{idol_name}",
        "koreanQuote": "韩语语录",
        "translation": "语录翻译 ({target_lang_name})",
        "context": "语境说明 ({target_lang_name})",
        "keywords": [ ...分析语录中的重点单词... ]
    }}
    """
    with st.spinner("正在连线爱豆..."):
        try:
            response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
            return parse_gemini_json(response.text)
        except Exception as e:
            st.error(f"API 请求失败: {e}")
            return None

def search_vocab_online(query):
    model = genai.GenerativeModel('gemini-2.0-flash')
    prompt = f"""
    任务: 词典搜索/联想
    查询: "{query}"
    定义语言: {target_lang_name}
    
    1. 如果查询是中文/英文等，找到对应的韩语单词。
    2. 如果查询是韩语，找到定义和2-3个相关词/近义词。
    3. 返回 4-6 个适合 TOPIK 学习的高质量单词列表。
    
    返回 JSON 数组:
    [
        {{
            "word": "单词",
            "original": "原型",
            "pronunciation": "发音",
            "hanja": "汉字",
            "pos": "词性",
            "level": "Beginner/Intermediate/Advanced",
            "meaning": "含义",
            "example": "例句",
            "exampleTranslation": "例句翻译",
            "usageNote": "用法说明"
        }}
    ]
    """
    with st.spinner("正在搜索词库..."):
        try:
            response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
            return parse_gemini_json(response.text)
        except Exception as e:
            st.error(f"搜索失败: {e}")
            return []

# --- UI 渲染组件 ---

def render_analyzed_text_html(data):
    """生成带颜色高亮的 HTML 文本"""
    if not data: return ""
    
    html_parts = []
    words = data.get('words', [])
    full_text = data.get('koreanText', "")
    
    # 简单的替换逻辑 (实际生产中最好按索引切片，这里简化处理)
    # 为了避免 Streamlit 中通过 HTML 点击交互的复杂性，我们仅做颜色展示
    # 详细交互通过下方的单词列表实现
    
    # 创建一个词的映射以便高亮
    highlighted_text = full_text
    sorted_words = sorted(words, key=lambda x: len(x['word']), reverse=True)
    
    # 这是一个简单的替换，不够完美但能用。
    # 在 Streamlit 中做完美的 interactive text 比较难，通常用 annotated_text 库
    # 这里我们用 CSS class
    
    display_html = f'<div style="font-size: 1.2rem; line-height: 2.0; text-align: justify;">'
    
    # 这里我们无法轻易地在 HTML 中插入点击事件回传给 Python
    # 所以策略是：展示带有颜色的文本，下方列出所有单词的详细卡片
    
    # 为了展示效果，我们简单地把分析结果中的单词用 span 包裹
    # 注意：直接 replace 会有重叠问题，这里简化处理，仅作为视觉参考
    
    current_text = full_text
    for w in sorted_words:
        level_class = w['level'].lower().split()[0] # beginner, intermediate, advanced
        if level_class not in ['beginner', 'intermediate', 'advanced']: continue
        
        span = f'<span class="{level_class}" title="{w["meaning"]}">{w["word"]}</span>'
        # 这里的 replace 很危险，只是演示。生产环境需要基于索引重建字符串
        # current_text = current_text.replace(w['word'], span) 
    
    # 由于 replace 逻辑太脆弱，我们在 Streamlit 中改用：
    # 上方显示纯文本（或者大致高亮），下方显示单词卡片列表
    
    return f"""
    <div style="padding: 20px; background: #f8fafc; border-radius: 10px; margin-bottom: 20px;">
        <h3 style="color: #334155;">🇰🇷 原文</h3>
        <p style="font-family: 'Noto Sans KR', sans-serif; font-size: 1.1em;">{full_text}</p>
        <hr style="margin: 15px 0; border-color: #e2e8f0;">
        <h4 style="color: #64748b;">🇨🇳 翻译</h4>
        <p style="color: #475569;">{data.get('translation')}</p>
    </div>
    """

def render_word_list(words, context_key):
    """渲染单词列表，带添加按钮和发音"""
    st.markdown("### 📝 重点词汇分析")
    st.caption("点击 '🔈' 听发音，点击 '➕' 加入生词本")
    
    cols = st.columns(3)
    for i, word in enumerate(words):
        with cols[i % 3]:
            level_color = {
                "Beginner": "#facc15", # Yellow
                "Intermediate": "#22c55e", # Green
                "Advanced": "#a855f7"    # Purple
            }.get(word.get('level', 'Beginner').split()[0], "#cbd5e1")
            
            level_label = word.get('level', '').replace("TOPIK ", "")
            
            with st.container(border=True):
                # 头部
                st.markdown(f"**{word['word']}** <span style='font-size:0.8em; color:gray'>({word.get('hanja', '')})</span>", unsafe_allow_html=True)
                st.markdown(f"<span style='background-color:{level_color}20; color:{level_color}; padding:2px 6px; border-radius:10px; font-size:0.7em; font-weight:bold'>{level_label}</span> <span style='font-size:0.8em; font-family:monospace'>{word['pos']}</span>", unsafe_allow_html=True)
                
                # 原型 & 发音
                st.text(f"原: {word['original']} | 音: {word['pronunciation']}")
                st.markdown(f"**意:** {word['meaning']}")
                
                # 笔记
                if word.get('usageNote'):
                    st.info(word['usageNote'])
                
                # 交互按钮
                c1, c2 = st.columns([1, 1])
                with c1:
                    if st.button("🔈", key=f"audio_{context_key}_{i}"):
                        audio = get_audio_bytes(word['word'])
                        if audio: st.audio(audio, format='audio/mp3', autoplay=True)
                with c2:
                    is_added = any(w['word'] == word['word'] for w in st.session_state.vocab_list)
                    if is_added:
                        st.button("已加", key=f"added_{context_key}_{i}", disabled=True)
                    else:
                        if st.button("➕", key=f"add_{context_key}_{i}"):
                            st.session_state.vocab_list.append(word)
                            st.rerun()
                
                # 例句
                with st.expander("查看例句"):
                    st.markdown(f"🇰🇷 {word['example']}")
                    st.markdown(f"🇨🇳 {word['exampleTranslation']}")
                    if st.button("🔈 例句", key=f"ex_audio_{context_key}_{i}"):
                         audio = get_audio_bytes(word['example'])
                         if audio: st.audio(audio, format='audio/mp3', autoplay=True)

# --- 主程序 Tabs ---
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "🧠 智能翻译", 
    "📖 AI 文章", 
    "⭐ 生词本", 
    "🗂️ 记忆闪卡", 
    "🎤 爱豆语录"
])

# === Tab 1: 智能翻译 ===
with tab1:
    st.header("交互式智能翻译")
    
    col_in, col_set = st.columns([3, 1])
    with col_in:
        input_method = st.radio("输入方式", ["文本输入", "文件上传 (PDF/TXT)"], horizontal=True)
        input_text = ""
        
        if input_method == "文本输入":
            input_text = st.text_area("请输入韩语文本或其他语言...", height=150)
        else:
            uploaded_file = st.file_uploader("上传文件", type=['txt', 'pdf'])
            if uploaded_file:
                input_text = extract_text_from_file(uploaded_file)
                if input_text:
                    st.success(f"已提取 {len(input_text)} 个字符")
    
    with col_set:
        politeness = st.selectbox("敬语等级", ["Polite (해요체)", "Formal (하십시오체)", "Casual (해체)"])
        dialect = st.selectbox("方言/地区", ["Standard (Seoul)", "Busan/Gyeongsang", "Jeju", "Jeolla"])
    
    if st.button("开始分析", type="primary", disabled=not input_text):
        if not api_key:
            st.error("请先在侧边栏设置 API Key")
        else:
            result = analyze_text(input_text, politeness, dialect)
            if result:
                st.session_state.translator_result = result
    
    # 显示结果
    if st.session_state.translator_result:
        res = st.session_state.translator_result
        st.markdown("---")
        c_play, c_content = st.columns([1, 10])
        with c_play:
            if st.button("🔊 全文朗读"):
                audio = get_audio_bytes(res['koreanText'])
                if audio: st.audio(audio, format='audio/mp3', autoplay=True)
        
        st.markdown(render_analyzed_text_html(res), unsafe_allow_html=True)
        render_word_list(res.get('words', []), "trans")

# === Tab 2: AI 文章 ===
with tab2:
    st.header("AI 分级阅读生成")
    topic = st.text_input("输入文章主题 (例如: 韩国的咖啡文化, 中秋节)...")
    
    if st.button("生成文章", type="primary", disabled=not topic):
        if not api_key:
            st.error("请先配置 API Key")
        else:
            result = generate_article(topic)
            if result:
                st.session_state.article_result = result
    
    if st.session_state.article_result:
        res = st.session_state.article_result
        st.markdown("---")
        
        # 颜色图例
        st.markdown("""
        <div style="margin-bottom: 10px;">
            <span class="beginner">初级 (Yellow)</span>
            <span class="intermediate">中级 (Green)</span>
            <span class="advanced">高级 (Purple)</span>
        </div>
        """, unsafe_allow_html=True)
        
        if st.button("🔊 朗读文章"):
             audio = get_audio_bytes(res['koreanText'])
             if audio: st.audio(audio, format='audio/mp3', autoplay=True)

        st.markdown(render_analyzed_text_html(res), unsafe_allow_html=True)
        render_word_list(res.get('words', []), "article")

# === Tab 3: 生词本 ===
with tab3:
    st.header("我的生词本")
    
    # 工具栏
    col_search, col_filter, col_add = st.columns([2, 2, 1])
    with col_search:
        search_query = st.text_input("搜索生词本...", placeholder="输入单词或含义")
    with col_filter:
        filter_level = st.selectbox("等级筛选", ["全部", "Beginner", "Intermediate", "Advanced"])
    with col_add:
        online_search_q = st.text_input("在线搜词", placeholder="输入中文/韩文...")
        if st.button("🔍 搜索并添加") and online_search_q:
            if api_key:
                results = search_vocab_online(online_search_q)
                if results:
                    st.session_state.online_vocab_results = results
            else:
                st.error("需要 API Key")

    # 处理在线搜索结果
    if 'online_vocab_results' in st.session_state and st.session_state.online_vocab_results:
        st.info(f"找到 {len(st.session_state.online_vocab_results)} 个相关单词:")
        render_word_list(st.session_state.online_vocab_results, "online_search")
        if st.button("清除搜索结果"):
            del st.session_state.online_vocab_results
            st.rerun()
        st.divider()

    # 显示生词列表
    filtered_vocab = [
        w for w in st.session_state.vocab_list 
        if (search_query.lower() in w['word'].lower() or search_query.lower() in w['meaning'].lower())
        and (filter_level == "全部" or filter_level in w['level'])
    ]
    
    if not filtered_vocab:
        st.info("生词本为空或没有匹配的单词。去前面的板块添加一些吧！")
    else:
        st.write(f"共 {len(filtered_vocab)} 个单词")
        # 使用 Grid 布局显示卡片
        for i in range(0, len(filtered_vocab), 2):
            row_cols = st.columns(2)
            for j in range(2):
                if i + j < len(filtered_vocab):
                    word = filtered_vocab[i+j]
                    with row_cols[j]:
                        with st.container(border=True):
                            c_head, c_del = st.columns([5, 1])
                            with c_head:
                                level_badge = word['level'].replace("TOPIK ", "")
                                color = "#facc15" if "Beginner" in word['level'] else "#22c55e" if "Intermediate" in word['level'] else "#a855f7"
                                st.markdown(f"### {word['word']} <span style='font-size:0.6em; background:{color}30; color:{color}; padding:2px 5px; border-radius:5px'>{level_badge}</span>", unsafe_allow_html=True)
                            with c_del:
                                if st.button("🗑️", key=f"del_{word['word']}_{i+j}"):
                                    st.session_state.vocab_list.remove(word)
                                    st.rerun()
                            
                            st.text(f"原: {word['original']} | {word['pos']}")
                            st.markdown(f"**{word['meaning']}**")
                            
                            # 双语音频
                            c_audio1, c_audio2 = st.columns(2)
                            with c_audio1:
                                if st.button(f"🔊 {word['word']}", key=f"v_a1_{i+j}"):
                                    audio = get_audio_bytes(word['word'])
                                    if audio: st.audio(audio, format='audio/mp3', autoplay=True)
                            with c_audio2:
                                if word['word'] != word['original']:
                                    if st.button(f"🔊 {word['original']}", key=f"v_a2_{i+j}"):
                                        audio = get_audio_bytes(word['original'])
                                        if audio: st.audio(audio, format='audio/mp3', autoplay=True)

                            if word.get('usageNote'):
                                st.caption(f"📝 {word['usageNote']}")
                            
                            with st.expander("例句"):
                                st.write(word['example'])
                                st.caption(word['exampleTranslation'])

# === Tab 4: 记忆闪卡 ===
with tab4:
    st.header("🗂️ 单词闪卡复习")
    
    if not st.session_state.vocab_list:
        st.warning("生词本为空，请先添加单词！")
    else:
        col_mode, col_stat = st.columns([1, 1])
        with col_mode:
            mode = st.radio("模式", ["韩 -> 中", "中 -> 韩"], horizontal=True)
        
        # 初始化/重置队列
        if st.button("🔄 重新洗牌 / 开始"):
            st.session_state.flashcard_queue = random.sample(st.session_state.vocab_list, len(st.session_state.vocab_list))
            st.session_state.current_flashcard_index = 0
            st.session_state.flashcard_flipped = False
            st.rerun()

        if st.session_state.flashcard_queue:
            idx = st.session_state.current_flashcard_index
            if idx < len(st.session_state.flashcard_queue):
                card = st.session_state.flashcard_queue[idx]
                
                # 进度
                st.progress((idx + 1) / len(st.session_state.flashcard_queue), text=f"进度: {idx + 1} / {len(st.session_state.flashcard_queue)}")
                
                # 卡片区域
                with st.container(border=True):
                    st.markdown("<div style='height: 20px'></div>", unsafe_allow_html=True) # Spacer
                    
                    if not st.session_state.flashcard_flipped:
                        # === 正面 ===
                        content = card['original'] if mode == "韩 -> 中" else card['meaning']
                        st.markdown(f"<h1 style='text-align: center; font-size: 3em;'>{content}</h1>", unsafe_allow_html=True)
                        if mode == "韩 -> 中":
                            col_au, _ = st.columns([1, 10])
                            with col_au: 
                                if st.button("🔊", key="fc_front_audio"):
                                    audio = get_audio_bytes(card['original'])
                                    if audio: st.audio(audio, format='audio/mp3', autoplay=True)
                        st.markdown("<div style='text-align: center; color: gray; margin-top: 20px;'>点击下方按钮翻转</div>", unsafe_allow_html=True)
                    else:
                        # === 背面 ===
                        back_main = card['meaning'] if mode == "韩 -> 中" else card['original']
                        st.markdown(f"<h2 style='text-align: center; color: #4f46e5;'>{back_main}</h2>", unsafe_allow_html=True)
                        
                        st.markdown(f"<p style='text-align: center;'><b>{card['pos']}</b> | {card.get('level', '').replace('TOPIK ', '')}</p>", unsafe_allow_html=True)
                        
                        if mode == "中 -> 韩":
                             col_au, _ = st.columns([1, 10])
                             with col_au:
                                 if st.button("🔊", key="fc_back_audio"):
                                     audio = get_audio_bytes(card['original'])
                                     if audio: st.audio(audio, format='audio/mp3', autoplay=True)

                        if card.get('usageNote'):
                            st.info(card['usageNote'])
                        
                        st.markdown("---")
                        st.markdown(f"**例句:** {card['example']}")
                        st.markdown(f"_{card['exampleTranslation']}_")

                    st.markdown("<div style='height: 20px'></div>", unsafe_allow_html=True) # Spacer

                # 控制按钮
                c1, c2 = st.columns([1, 1])
                with c1:
                    if st.button("翻转卡片", use_container_width=True):
                        st.session_state.flashcard_flipped = not st.session_state.flashcard_flipped
                        st.rerun()
                with c2:
                    if st.button("下一个 ➡️", use_container_width=True, type="primary"):
                        if st.session_state.current_flashcard_index < len(st.session_state.flashcard_queue) - 1:
                            st.session_state.current_flashcard_index += 1
                            st.session_state.flashcard_flipped = False
                            st.rerun()
                        else:
                            st.balloons()
                            st.success("复习完成！")
            else:
                st.success("所有卡片已复习完毕！")

# === Tab 5: 爱豆语录 ===
with tab5:
    st.header("🎤 和爱豆一起学韩语")
    
    c_input, c_display = st.columns([1, 1])
    
    with c_input:
        idol_name = st.text_input("爱豆名字 (例如: 田柾国, IU)")
        keyword = st.text_input("关键词或句子 (例如: 梦想, 努力, 晚安)")
        
        if st.button("生成语录", type="primary", disabled=not (idol_name and keyword)):
            if not api_key:
                st.error("请先配置 API Key")
            else:
                result = get_idol_quote(idol_name, keyword)
                if result:
                    st.session_state.idol_result = result
    
    with c_display:
        if st.session_state.idol_result:
            res = st.session_state.idol_result
            
            st.markdown(f"""
            <div style="background: linear-gradient(135deg, #1e1b4b, #312e81); color: white; padding: 30px; border-radius: 20px; text-align: center; box-shadow: 0 10px 25px rgba(0,0,0,0.2);">
                <h2 style="font-family: 'Noto Sans KR'; font-size: 1.8em; margin-bottom: 10px;">"{res['koreanQuote']}"</h2>
                <p style="color: #cbd5e1; font-style: italic; margin-bottom: 20px;">{res['translation']}</p>
                <div style="background: rgba(255,255,255,0.1); padding: 10px; border-radius: 10px; text-align: left;">
                    <small style="text-transform: uppercase; color: #94a3b8; font-weight: bold;">CONTEXT</small>
                    <p style="font-size: 0.9em; margin: 0;">{res['context']}</p>
                </div>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown("")
            if st.button("🔊 听爱豆说"):
                 audio = get_audio_bytes(res['koreanQuote'])
                 if audio: st.audio(audio, format='audio/mp3', autoplay=True)
            
            st.divider()
            render_word_list(res.get('keywords', []), "idol")

# --- Footer ---
st.markdown("---")
st.caption("K-Linguo AI | Powered by Google Gemini | Streamlit Implementation")