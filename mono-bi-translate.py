import os
import re
import json
import subprocess
import threading
from pathlib import Path
from faster_whisper import WhisperModel
import ollama
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# ==================== 配置 ====================
WHISPER_PATH = r"D:\AI_models\whisper_models\large-v3"
QWEN_MODEL = "qwen2.5:7b"
DEVICE = "cpu"

# 显示参数（根据视频平台调整）
MAX_DISPLAY_DURATION = 2.3  # 单句最长显示时间（秒）
MAX_CHARS_CN = 15  # 中文最多字数
MAX_WORDS_EN = 6  # 英文最多词数
# ===============================================

os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
os.environ["MKL_NUM_THREADS"] = "2"
os.environ["OMP_NUM_THREADS"] = "2"


class SubtitleGeneratorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("🎬 双语字幕生成工具 - Whisper + Qwen")
        self.root.geometry("900x700")
        self.root.resizable(True, True)

        # 设置样式
        style = ttk.Style()
        style.theme_use('clam')

        # 状态变量
        self.media_files = []  # 改为通用媒体文件
        self.is_processing = False
        self.whisper_model = None

        self.create_widgets()
        self.check_dependencies()

    def create_widgets(self):
        # 主容器
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(4, weight=1)

        # 标题
        title_label = ttk.Label(main_frame, text="🎬 双语字幕生成工具 (支持视频/音频)",
                                font=('Microsoft YaHei', 16, 'bold'))
        title_label.grid(row=0, column=0, pady=(0, 10), sticky=tk.W)

        # 配置区域
        config_frame = ttk.LabelFrame(main_frame, text="⚙️ 配置", padding="10")
        config_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        config_frame.columnconfigure(1, weight=1)

        # 显示时长
        ttk.Label(config_frame, text="最长显示时长(秒):").grid(row=0, column=0, sticky=tk.W, padx=(0, 10))
        self.duration_var = tk.StringVar(value=str(MAX_DISPLAY_DURATION))
        duration_entry = ttk.Entry(config_frame, textvariable=self.duration_var, width=10)
        duration_entry.grid(row=0, column=1, sticky=tk.W)

        # 中文字数
        ttk.Label(config_frame, text="中文最多字数:").grid(row=0, column=2, sticky=tk.W, padx=(20, 10))
        self.cn_chars_var = tk.StringVar(value=str(MAX_CHARS_CN))
        cn_entry = ttk.Entry(config_frame, textvariable=self.cn_chars_var, width=10)
        cn_entry.grid(row=0, column=3, sticky=tk.W)

        # 英文词数
        ttk.Label(config_frame, text="英文最多词数:").grid(row=0, column=4, sticky=tk.W, padx=(20, 10))
        self.en_words_var = tk.StringVar(value=str(MAX_WORDS_EN))
        en_entry = ttk.Entry(config_frame, textvariable=self.en_words_var, width=10)
        en_entry.grid(row=0, column=5, sticky=tk.W)

        # 处理模式选择
        ttk.Label(config_frame, text="处理模式:").grid(row=1, column=0, sticky=tk.W, pady=(10, 0))
        self.process_mode_var = tk.StringVar(value="subtitle_only")
        mode_frame = ttk.Frame(config_frame)
        mode_frame.grid(row=1, column=1, columnspan=5, sticky=tk.W, pady=(10, 0))

        ttk.Radiobutton(mode_frame, text="仅生成字幕", variable=self.process_mode_var,
                        value="subtitle_only").pack(side=tk.LEFT, padx=(0, 15))
        ttk.Radiobutton(mode_frame, text="生成字幕+一键烧录", variable=self.process_mode_var,
                        value="auto_burn").pack(side=tk.LEFT, padx=(0, 15))
        ttk.Radiobutton(mode_frame, text="仅烧录(需先准备SRT)", variable=self.process_mode_var,
                        value="burn_only").pack(side=tk.LEFT, padx=(0, 15))
        ttk.Radiobutton(mode_frame, text="仅识别(无翻译)", variable=self.process_mode_var,
                        value="recognize_only").pack(side=tk.LEFT)

        # 文件选择区域
        file_frame = ttk.LabelFrame(main_frame, text="📁 文件选择 (视频/音频)", padding="10")
        file_frame.grid(row=2, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        file_frame.columnconfigure(0, weight=1)

        # 文件列表
        list_frame = ttk.Frame(file_frame)
        list_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        list_frame.columnconfigure(0, weight=1)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))

        self.file_listbox = tk.Listbox(list_frame, height=5, yscrollcommand=scrollbar.set)
        self.file_listbox.grid(row=0, column=0, sticky=(tk.W, tk.E))
        scrollbar.config(command=self.file_listbox.yview)

        # 按钮区
        button_frame = ttk.Frame(file_frame)
        button_frame.grid(row=1, column=0, pady=(10, 0))

        ttk.Button(button_frame, text="➕ 添加视频/音频", command=self.add_files).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="📂 添加文件夹", command=self.add_folder).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🗑️ 清空列表", command=self.clear_files).pack(side=tk.LEFT, padx=5)

        # 烧录模式专用：字幕文件选择
        self.srt_selection_frame = ttk.LabelFrame(file_frame, text="📝 字幕文件选择 (仅烧录模式)", padding="10")
        self.srt_selection_frame.grid(row=2, column=0, sticky=(tk.W, tk.E), pady=(10, 0))

        ttk.Button(self.srt_selection_frame, text="📄 添加字幕文件 (SRT)",
                   command=self.add_srt_files).pack(side=tk.LEFT, padx=5)
        ttk.Button(self.srt_selection_frame, text="🗑️ 清空字幕",
                   command=self.clear_srt_files).pack(side=tk.LEFT, padx=5)

        # 字幕文件列表
        srt_list_frame = ttk.Frame(self.srt_selection_frame)
        srt_list_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        srt_scrollbar = ttk.Scrollbar(srt_list_frame)
        srt_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.srt_listbox = tk.Listbox(srt_list_frame, height=3, yscrollcommand=srt_scrollbar.set)
        self.srt_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        srt_scrollbar.config(command=self.srt_listbox.yview)

        # 初始隐藏字幕选择区域
        self.srt_selection_frame.grid_remove()

        # 监听模式变化
        self.process_mode_var.trace('w', self.on_mode_change)

        # 状态变量：字幕文件列表
        self.srt_files = []

        # 控制按钮
        control_frame = ttk.Frame(main_frame)
        control_frame.grid(row=3, column=0, pady=(0, 10))

        self.start_button = ttk.Button(control_frame, text="▶️ 开始处理",
                                       command=self.start_processing, style='Accent.TButton')
        self.start_button.pack(side=tk.LEFT, padx=5)

        self.stop_button = ttk.Button(control_frame, text="⏹️ 停止",
                                      command=self.stop_processing, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=5)

        # 进度条
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(main_frame, variable=self.progress_var,
                                            maximum=100, mode='determinate')
        self.progress_bar.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=(0, 5))

        # 日志区域
        log_frame = ttk.LabelFrame(main_frame, text="📋 处理日志", padding="10")
        log_frame.grid(row=5, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 10))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        main_frame.rowconfigure(5, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, wrap=tk.WORD)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        # 状态栏
        self.status_label = ttk.Label(main_frame, text="就绪", relief=tk.SUNKEN)
        self.status_label.grid(row=6, column=0, sticky=(tk.W, tk.E))

    def log(self, message):
        """添加日志"""
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.update()

    def update_status(self, message):
        """更新状态栏"""
        self.status_label.config(text=message)
        self.root.update()

    def check_dependencies(self):
        """检查依赖"""
        self.log("检查依赖环境...")

        # 检查FFmpeg
        if self.check_ffmpeg():
            self.log("✅ FFmpeg 已安装")
        else:
            self.log("⚠️ FFmpeg 未安装 - 字幕烧录功能不可用")

        # 检查Ollama
        try:
            ollama.list()
            self.log(f"✅ Ollama 已就绪 - 模型: {QWEN_MODEL}")
        except Exception as e:
            self.log(f"⚠️ Ollama 未运行 - 翻译功能不可用")

        self.log("=" * 80)

    def check_ffmpeg(self):
        """检查FFmpeg"""
        try:
            result = subprocess.run(['ffmpeg', '-version'],
                                    capture_output=True, text=True)
            return result.returncode == 0
        except FileNotFoundError:
            return False

    def is_audio_file(self, path):
        """判断是否为音频文件"""
        audio_exts = {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma"}
        return Path(path).suffix.lower() in audio_exts

    def add_files(self):
        """添加文件"""
        files = filedialog.askopenfilenames(
            title="选择视频或音频文件",
            filetypes=[
                ("所有媒体文件", "*.mp4 *.mkv *.avi *.mov *.ts *.webm *.mp3 *.wav *.flac *.aac *.m4a *.ogg"),
                ("视频文件", "*.mp4 *.mkv *.avi *.mov *.ts *.webm"),
                ("音频文件", "*.mp3 *.wav *.flac *.aac *.m4a *.ogg *.wma")
            ])

        for file in files:
            if file not in self.media_files:
                self.media_files.append(file)
                file_type = "🎵" if self.is_audio_file(file) else "🎬"
                self.file_listbox.insert(tk.END, f"{file_type} {Path(file).name}")

        self.update_status(f"已添加 {len(files)} 个文件，共 {len(self.media_files)} 个")

    def add_folder(self):
        """添加文件夹"""
        folder = filedialog.askdirectory(title="选择文件夹")
        if not folder:
            return

        extensions = {".mp4", ".mkv", ".avi", ".mov", ".ts", ".webm",
                      ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma"}
        files = [str(p) for p in Path(folder).rglob("*") if p.suffix.lower() in extensions]

        added = 0
        for file in files:
            if file not in self.media_files:
                self.media_files.append(file)
                file_type = "🎵" if self.is_audio_file(file) else "🎬"
                self.file_listbox.insert(tk.END, f"{file_type} {Path(file).name}")
                added += 1

        self.update_status(f"从文件夹添加 {added} 个文件，共 {len(self.media_files)} 个")

    def on_mode_change(self, *args):
        """模式切换时的回调"""
        mode = self.process_mode_var.get()
        if mode == "burn_only":
            self.srt_selection_frame.grid()
        else:
            self.srt_selection_frame.grid_remove()

    def add_srt_files(self):
        """添加字幕文件"""
        files = filedialog.askopenfilenames(
            title="选择SRT字幕文件",
            filetypes=[("字幕文件", "*.srt")])

        for file in files:
            if file not in self.srt_files:
                self.srt_files.append(file)
                self.srt_listbox.insert(tk.END, Path(file).name)

        self.update_status(f"已添加 {len(files)} 个字幕文件，共 {len(self.srt_files)} 个")

    def clear_srt_files(self):
        """清空字幕文件列表"""
        self.srt_files.clear()
        self.srt_listbox.delete(0, tk.END)
        self.update_status("字幕文件列表已清空")

    def clear_files(self):
        """清空文件列表"""
        self.media_files.clear()
        self.file_listbox.delete(0, tk.END)
        self.update_status("文件列表已清空")

    def start_processing(self):
        """开始处理"""
        mode = self.process_mode_var.get()

        # 根据模式验证文件
        if mode == "burn_only":
            # 烧录模式：需要视频+SRT配对
            if not self.media_files:
                messagebox.showwarning("警告", "请先添加视频文件！")
                return

            # 检查是否有音频文件
            audio_files = [f for f in self.media_files if self.is_audio_file(f)]
            if audio_files:
                messagebox.showwarning("警告", "烧录模式不支持音频文件！\n请移除音频文件或选择其他模式。")
                return

            # 如果用户添加了字幕文件，使用用户指定的字幕
            if self.srt_files:
                # 检查数量是否匹配
                if len(self.srt_files) != len(self.media_files):
                    response = messagebox.askyesno(
                        "数量不匹配",
                        f"视频文件：{len(self.media_files)} 个\n"
                        f"字幕文件：{len(self.srt_files)} 个\n\n"
                        f"数量不匹配，将按顺序一一对应烧录。\n"
                        f"多余的文件将被忽略。\n\n"
                        f"是否继续？"
                    )
                    if not response:
                        return
            else:
                # 没有指定字幕，自动查找
                missing_srt = []
                for video_path in self.media_files:
                    srt_path = Path(video_path).with_suffix('.srt')
                    if not srt_path.exists():
                        # 尝试查找【双语·Qwen优化版】.srt
                        srt_path = Path(video_path).with_name(Path(video_path).stem + "【双语·Qwen优化版】.srt")
                        if not srt_path.exists():
                            # 尝试查找【语音识别】.srt
                            srt_path = Path(video_path).with_name(Path(video_path).stem + "【语音识别】.srt")
                            if not srt_path.exists():
                                missing_srt.append(Path(video_path).name)

                if missing_srt:
                    response = messagebox.askyesno(
                        "缺少字幕文件",
                        f"以下视频缺少SRT文件:\n\n" + "\n".join(missing_srt[:5]) +
                        (f"\n...还有{len(missing_srt) - 5}个" if len(missing_srt) > 5 else "") +
                        "\n\n是否继续处理其他视频？"
                    )
                    if not response:
                        return
        else:
            # 生成字幕模式
            if not self.media_files:
                messagebox.showwarning("警告", "请先添加媒体文件！")
                return

        if self.is_processing:
            return

        # 获取配置
        try:
            max_dur = float(self.duration_var.get())
            max_cn = int(self.cn_chars_var.get())
            max_en = int(self.en_words_var.get())
        except ValueError:
            messagebox.showerror("错误", "配置参数格式不正确！")
            return

        # 禁用按钮
        self.start_button.config(state=tk.DISABLED)
        self.stop_button.config(state=tk.NORMAL)
        self.is_processing = True

        # 在新线程中处理
        thread = threading.Thread(target=self.process_files,
                                  args=(max_dur, max_cn, max_en, mode))
        thread.daemon = True
        thread.start()

    def stop_processing(self):
        """停止处理"""
        self.is_processing = False
        self.update_status("正在停止...")

    def process_files(self, max_dur, max_cn, max_en, mode):
        """处理文件（在线程中运行）"""
        try:
            # 模式1：仅烧录字幕
            if mode == "burn_only":
                self.log("\n" + "=" * 80)
                self.log("【烧录模式】将已有字幕烧录到视频")
                self.log("=" * 80)

                burn_pairs = []

                # 如果用户指定了字幕文件，使用指定的字幕
                if self.srt_files:
                    self.log("使用用户指定的字幕文件\n")

                    # 按顺序配对
                    pair_count = min(len(self.media_files), len(self.srt_files))
                    for i in range(pair_count):
                        video_path = Path(self.media_files[i])
                        srt_path = Path(self.srt_files[i])

                        if srt_path.exists():
                            burn_pairs.append((video_path, srt_path))
                            self.log(f"✓ 配对：{video_path.name} ← {srt_path.name}")
                        else:
                            self.log(f"⚠️ 字幕不存在：{srt_path.name}")

                    if len(self.media_files) > len(self.srt_files):
                        self.log(f"\n⚠️ {len(self.media_files) - len(self.srt_files)} 个视频因字幕不足而跳过")
                    elif len(self.srt_files) > len(self.media_files):
                        self.log(f"\n⚠️ {len(self.srt_files) - len(self.media_files)} 个字幕未使用")

                else:
                    # 自动查找字幕文件
                    self.log("自动查找同名字幕文件\n")

                    for video_path in self.media_files:
                        video_path = Path(video_path)

                        # 查找对应的SRT文件（优先级顺序）
                        srt_candidates = [
                            video_path.with_suffix('.srt'),
                            video_path.with_name(video_path.stem + "【双语·Qwen优化版】.srt"),
                            video_path.with_name(video_path.stem + "【语音识别】.srt")
                        ]

                        srt_path = None
                        for candidate in srt_candidates:
                            if candidate.exists():
                                srt_path = candidate
                                break

                        if srt_path:
                            burn_pairs.append((video_path, srt_path))
                            self.log(f"✓ 找到：{video_path.name} ← {srt_path.name}")
                        else:
                            self.log(f"⚠️ 跳过（无字幕）：{video_path.name}")

                if not burn_pairs:
                    self.log("\n❌ 没有找到任何视频-字幕配对")
                    messagebox.showwarning("警告", "没有找到任何可烧录的视频-字幕配对！")
                    return

                self.log(f"\n准备烧录 {len(burn_pairs)} 对文件\n")
                self.log("=" * 80 + "\n")

                success_count = 0
                fail_count = 0

                for idx, (video_path, srt_path) in enumerate(burn_pairs, 1):
                    if not self.is_processing:
                        break

                    progress = (idx / len(burn_pairs)) * 100
                    self.progress_var.set(progress)

                    # 根据字幕类型命名输出文件
                    srt_name = srt_path.stem
                    if "双语" in srt_name or "Qwen" in srt_name:
                        suffix = "【双语字幕】"
                    elif "语音识别" in srt_name:
                        suffix = "【单语字幕】"
                    else:
                        suffix = "【带字幕】"

                    output_video = video_path.with_name(video_path.stem + suffix + ".mp4")

                    self.update_status(f"烧录中 ({idx}/{len(burn_pairs)}): {video_path.name}")
                    self.log(f"[{idx}/{len(burn_pairs)}] 烧录：{video_path.name}")
                    self.log(f"   字幕：{srt_path.name}")
                    self.log(f"   输出：{output_video.name}")

                    result = burn_subtitle_to_video(video_path, srt_path, output_video,
                                                    callback=self.log)

                    if result:
                        success_count += 1
                    else:
                        fail_count += 1

                    self.log("")

                self.log("=" * 80)
                self.log(f"烧录完成！成功：{success_count}  失败：{fail_count}")
                self.log("=" * 80)

                messagebox.showinfo("完成",
                                    f"烧录完成！\n\n成功：{success_count} 个\n失败：{fail_count} 个")

                self.progress_var.set(100)
                self.update_status("烧录完成！")
                return

            # 模式2/3/4：需要语音识别
            auto_burn = (mode == "auto_burn")
            recognize_only = (mode == "recognize_only")

            self.log("\n" + "=" * 80)
            self.log("【第一步】语音识别")
            self.log("=" * 80)

            # 加载Whisper
            self.update_status("加载 Whisper 模型...")
            self.log("正在加载 Whisper 模型...")
            self.whisper_model = WhisperModel(WHISPER_PATH, device=DEVICE,
                                              compute_type="int8", local_files_only=True)
            self.log("✅ Whisper 加载完成！\n")

            # 识别所有文件
            all_transcripts = {}
            total = len(self.media_files)

            for idx, path_str in enumerate(self.media_files, 1):
                if not self.is_processing:
                    break

                path = Path(path_str)
                is_audio = self.is_audio_file(path_str)
                file_type = "音频" if is_audio else "视频"

                self.progress_var.set(idx / total * 50)
                self.update_status(f"识别中 ({idx}/{total}): {path.name}")
                self.log(f"[{idx}/{total}] 识别{file_type}：{path.name}")

                try:
                    segments, info = self.whisper_model.transcribe(
                        str(path),
                        beam_size=5,
                        vad_filter=True,
                        temperature=0.0,
                        word_timestamps=True,
                        language=None
                    )
                    segments = list(segments)
                    is_zh = info.language and info.language.startswith("zh")

                    self.log(f"   原始识别 {len(segments)} 段 → 智能切割中...")
                    final_segments = []
                    for seg in segments:
                        split_segs = smart_split_pro(seg, max_dur=4.5, min_dur=1.5,
                                                     is_chinese=is_zh)
                        final_segments.extend(split_segs)

                    # 修复时间重叠
                    fixed_segments = []
                    last_end = 0
                    for (st, ed, txt) in final_segments:
                        if st < last_end:
                            st = last_end + 0.001
                        if ed <= st:
                            ed = st + 1.0
                        fixed_segments.append((st, ed, txt))
                        last_end = ed

                    all_transcripts[str(path)] = {
                        'segments': fixed_segments,
                        'is_chinese': is_zh,
                        'is_audio': is_audio
                    }
                    self.log(f"   ✅ 切割完成：{len(fixed_segments)} 句\n")

                except Exception as e:
                    self.log(f"   ❌ 识别失败：{e}\n")

            # 释放Whisper
            self.log("\n" + "=" * 80)
            self.log("【释放内存】卸载 Whisper 模型...")
            self.log("=" * 80)
            del self.whisper_model
            self.whisper_model = None
            import gc
            gc.collect()
            self.log("✅ 内存已释放！\n")

            # 仅识别模式：生成单语字幕
            if recognize_only:
                self.log("\n" + "=" * 80)
                self.log("【仅识别模式】生成单语字幕文件")
                self.log("=" * 80)

                for idx, (path_str, data) in enumerate(all_transcripts.items(), 1):
                    if not self.is_processing:
                        break

                    path = Path(path_str)
                    segments = data['segments']

                    progress = 50 + (idx / len(all_transcripts) * 50)
                    self.progress_var.set(progress)

                    self.log(f"[{idx}/{len(all_transcripts)}] 生成字幕：{path.name}")

                    lines = []
                    for i, (st, ed, txt) in enumerate(segments, 1):
                        lines.extend([
                            str(i),
                            f"{seconds_to_srt(st)} --> {seconds_to_srt(ed)}",
                            txt.strip(),
                            ""
                        ])

                    srt_content = "\n".join(lines)
                    output_file = path.with_name(path.stem + "【语音识别】.srt")
                    output_file.write_text(srt_content, encoding="utf-8")
                    self.log(f"   ✅ 字幕生成成功：{output_file.name}\n")

                self.progress_var.set(100)
                self.update_status("识别完成！")
                self.log("\n" + "=" * 80)
                self.log("✅ 语音识别完成！")
                self.log("=" * 80)

                messagebox.showinfo("完成",
                                    f"已生成 {len(all_transcripts)} 个字幕文件！\n\n"
                                    f"✅ 字幕文件：【语音识别】.srt\n\n"
                                    f"您可以修改字幕后，选择'仅烧录'模式来烧录到视频。")
                return

            # 翻译和生成双语字幕
            if not self.is_processing:
                return

            self.log("\n" + "=" * 80)
            self.log("【第二步】双语翻译 + 显示优化")
            self.log("=" * 80)

            generated_srt_files = {}

            for idx, (path_str, data) in enumerate(all_transcripts.items(), 1):
                if not self.is_processing:
                    break

                path = Path(path_str)
                segments = data['segments']
                is_zh = data['is_chinese']

                progress = 50 + (idx / len(all_transcripts) * 30)
                self.progress_var.set(progress)
                self.update_status(f"翻译中 ({idx}/{len(all_transcripts)}): {path.name}")
                self.log(f"[{idx}/{len(all_transcripts)}] 翻译中：{path.name}")
                self.log(f"   共 {len(segments)} 句...")

                lines = []
                subtitle_index = 1

                for i, (st, ed, txt) in enumerate(segments, 1):
                    if not self.is_processing:
                        break

                    if i % 10 == 0:
                        self.log(f"   进度：{i}/{len(segments)}...")

                    cn = txt if is_zh else translate_with_ollama(txt, to_en=False)
                    en = translate_with_ollama(txt, to_en=True) if is_zh else txt

                    display_segs = split_for_display(
                        cn, en, st, ed,
                        max_dur=max_dur,
                        max_chars_cn=max_cn,
                        max_words_en=max_en
                    )

                    for seg_start, seg_end, seg_cn, seg_en in display_segs:
                        lines.extend([
                            str(subtitle_index),
                            f"{seconds_to_srt(seg_start)} --> {seconds_to_srt(seg_end)}",
                            seg_cn,
                            seg_en,
                            ""
                        ])
                        subtitle_index += 1

                srt_content = "\n".join(lines)
                output_file = path.with_name(path.stem + "【双语·Qwen优化版】.srt")
                output_file.write_text(srt_content, encoding="utf-8")
                generated_srt_files[str(path)] = output_file
                self.log(f"   ✅ 字幕生成成功：{output_file.name}\n")

            # 模式3：一键烧录（仅视频文件）
            if auto_burn and self.is_processing:
                video_pairs = [(p, s) for p, s in generated_srt_files.items()
                               if not self.is_audio_file(p)]

                if video_pairs:
                    self.log("\n" + "=" * 80)
                    self.log("【第三步】字幕烧录到视频")
                    self.log("=" * 80)

                    success_count = 0
                    fail_count = 0

                    for idx, (video_path_str, srt_path) in enumerate(video_pairs, 1):
                        if not self.is_processing:
                            break

                        video_path = Path(video_path_str)
                        output_video = video_path.with_name(video_path.stem + "【带字幕】.mp4")

                        progress = 80 + (idx / len(video_pairs) * 20)
                        self.progress_var.set(progress)

                        self.update_status(f"烧录中 ({idx}/{len(video_pairs)}): {video_path.name}")
                        self.log(f"[{idx}/{len(video_pairs)}] {video_path.name}")

                        result = burn_subtitle_to_video(video_path, srt_path, output_video,
                                                        callback=self.log)

                        if result:
                            success_count += 1
                        else:
                            fail_count += 1

                        self.log("")

                    self.log("=" * 80)
                    self.log(f"烧录完成！成功：{success_count}  失败：{fail_count}")
                    self.log("=" * 80)

                    # 统计音频文件数量
                    audio_count = len([p for p in generated_srt_files.keys() if self.is_audio_file(p)])
                    if audio_count > 0:
                        self.log(f"ℹ️ {audio_count} 个音频文件已生成字幕，跳过烧录")

            # 完成
            self.progress_var.set(100)
            self.update_status("处理完成！")
            self.log("\n" + "=" * 80)
            self.log("✅ 全部处理完成！")
            self.log("=" * 80)

            # 统计各类文件
            audio_count = len([p for p in all_transcripts.keys() if all_transcripts[p]['is_audio']])
            video_count = len(all_transcripts) - audio_count

            if auto_burn:
                messagebox.showinfo("完成",
                                    f"已成功处理 {len(all_transcripts)} 个文件！\n\n"
                                    f"📊 统计：\n"
                                    f"   视频：{video_count} 个\n"
                                    f"   音频：{audio_count} 个\n\n"
                                    f"✅ 字幕文件：【双语·Qwen优化版】.srt\n"
                                    f"✅ 视频文件：【带字幕】.mp4\n"
                                    f"ℹ️ 音频文件仅生成字幕")
            else:
                messagebox.showinfo("完成",
                                    f"已生成 {len(all_transcripts)} 个字幕文件！\n\n"
                                    f"📊 统计：\n"
                                    f"   视频：{video_count} 个\n"
                                    f"   音频：{audio_count} 个\n\n"
                                    f"✅ 字幕文件：【双语·Qwen优化版】.srt\n\n"
                                    f"您可以修改字幕后，选择'仅烧录'模式来烧录到视频。")

        except Exception as e:
            self.log(f"\n❌ 错误：{e}")
            import traceback
            self.log(traceback.format_exc())
            messagebox.showerror("错误", str(e))

        finally:
            self.is_processing = False
            self.start_button.config(state=tk.NORMAL)
            self.stop_button.config(state=tk.DISABLED)
            self.progress_var.set(0)


# ==================== 核心函数（保持原有逻辑）====================

def seconds_to_srt(t):
    """时间转SRT格式"""
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def smart_split_pro(seg, max_dur=4.5, min_dur=1.5, is_chinese=False):
    """智能切割（保持原有逻辑）"""
    text = seg.text.strip()
    orig_start = seg.start
    orig_end = seg.end

    if min_dur <= (orig_end - orig_start) <= max_dur + 0.5:
        return [(orig_start, orig_end, text)]

    if hasattr(seg, "words") and seg.words:
        new_segs = []
        current_words = []
        current_start = None
        strong_punct = "。!?！?"
        weak_punct = "，,;；、"

        for i, word_obj in enumerate(seg.words):
            w = word_obj.word.strip()
            if not w:
                continue

            if current_start is None:
                current_start = word_obj.start

            current_words.append(w)
            current_end = word_obj.end
            current_text = "".join(current_words) if is_chinese else " ".join(current_words)
            current_dur = current_end - current_start

            should_break = False

            if w[-1] in strong_punct and current_dur >= 1.5:
                should_break = True
            elif w[-1] in weak_punct and current_dur >= 2.5:
                should_break = True
            elif current_dur >= max_dur:
                should_break = True

            if should_break:
                dur = current_end - current_start
                if dur < min_dur:
                    current_end = current_start + min_dur
                new_segs.append((current_start, current_end, current_text))
                current_words = []
                current_start = None

        if current_words and current_start is not None:
            final_text = "".join(current_words) if is_chinese else " ".join(current_words)
            final_end = orig_end
            if final_end - current_start < min_dur:
                final_end = current_start + min_dur
            new_segs.append((current_start, final_end, final_text))

        return new_segs if new_segs else [(orig_start, orig_end, text)]

    return [(orig_start, orig_end, text)]


def translate_with_ollama(text, to_en=True):
    """使用 Ollama + Qwen 翻译"""
    target = "English" if to_en else "Chinese"
    prompt = f"Translate to {target}, keep it natural and concise for video subtitles:\n{text}"

    try:
        response = ollama.generate(
            model=QWEN_MODEL,
            prompt=prompt,
            options={
                'temperature': 0.3,
                'num_predict': 200
            }
        )
        return response['response'].strip()
    except Exception as e:
        print(f"翻译失败: {e}")
        return text


def smart_split_text_cn(text, target_parts, max_chars=15):
    """智能切分中文文本"""
    if len(text) <= max_chars:
        return [text]

    strong_punct = "。！？!?"
    weak_punct = "，,；;、"

    parts = []
    current = ""

    for char in text:
        current += char

        if char in strong_punct and len(current) >= max_chars * 0.6:
            parts.append(current.strip())
            current = ""
        elif char in weak_punct and len(current) >= max_chars * 0.8:
            parts.append(current.strip())
            current = ""
        elif len(current) >= max_chars:
            parts.append(current.strip())
            current = ""

    if current.strip():
        parts.append(current.strip())

    return [p for p in parts if p.strip()]


def smart_split_text_en(text, target_parts, max_words=6):
    """智能切分英文文本"""
    words = text.split()
    if len(words) <= max_words:
        return [text]

    parts = []
    current_words = []

    for word in words:
        current_words.append(word)

        has_punct = any(p in word for p in ",.!?;:")

        if has_punct and len(current_words) >= max_words * 0.6:
            parts.append(' '.join(current_words))
            current_words = []
        elif len(current_words) >= max_words:
            parts.append(' '.join(current_words))
            current_words = []

    if current_words:
        parts.append(' '.join(current_words))

    return [p for p in parts if p.strip()]


def split_for_display(cn_text, en_text, start_time, end_time,
                      max_dur=2.3, max_chars_cn=15, max_words_en=6):
    """第二阶段切割：根据显示需求精细切割"""
    total_dur = end_time - start_time
    cn_len = len(cn_text.replace(" ", ""))
    en_words = len(en_text.split())

    need_split = (
            total_dur > max_dur or
            cn_len > max_chars_cn or
            en_words > max_words_en
    )

    if not need_split:
        return [(start_time, end_time, cn_text, en_text)]

    num_splits_time = int(total_dur / max_dur) + (1 if total_dur % max_dur > 0.3 else 0)
    num_splits_cn = int(cn_len / max_chars_cn) + (1 if cn_len % max_chars_cn > 3 else 0)
    num_splits_en = int(en_words / max_words_en) + (1 if en_words % max_words_en > 1 else 0)

    num_splits = max(num_splits_time, num_splits_cn, num_splits_en)
    num_splits = max(2, min(num_splits, 4))

    cn_parts = smart_split_text_cn(cn_text, num_splits, max_chars_cn)
    en_parts = smart_split_text_en(en_text, num_splits, max_words_en)

    # 平衡中英文分段数
    while len(en_parts) > len(cn_parts) and len(en_parts) > 1:
        min_idx = min(range(len(en_parts) - 1),
                      key=lambda i: len(en_parts[i]) + len(en_parts[i + 1]))
        en_parts[min_idx] = en_parts[min_idx] + " " + en_parts[min_idx + 1]
        en_parts.pop(min_idx + 1)

    while len(cn_parts) > len(en_parts) and len(cn_parts) > 1:
        min_idx = min(range(len(cn_parts) - 1),
                      key=lambda i: len(cn_parts[i]) + len(cn_parts[i + 1]))
        cn_parts[min_idx] = cn_parts[min_idx] + cn_parts[min_idx + 1]
        cn_parts.pop(min_idx + 1)

    result = []
    num_parts = len(cn_parts)
    seg_dur = total_dur / num_parts

    for i in range(num_parts):
        seg_start = start_time + i * seg_dur
        seg_end = start_time + (i + 1) * seg_dur
        if i == num_parts - 1:
            seg_end = end_time

        result.append((seg_start, seg_end, cn_parts[i].strip(), en_parts[i].strip()))

    return result


def burn_subtitle_to_video(video_path, srt_path, output_path, callback=None):
    """使用FFmpeg将字幕烧录到视频"""
    srt_path_str = str(srt_path).replace('\\', '/').replace(':', '\\:')

    style = (
        "FontName=Microsoft YaHei,"
        "FontSize=24,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "Bold=1,"
        "Outline=2,"
        "Shadow=1,"
        "Alignment=2,"
        "MarginV=40"
    )

    cmd = [
        'ffmpeg', '-y',
        '-i', str(video_path),
        '-vf', f"subtitles='{srt_path_str}':force_style='{style}'",
        '-c:a', 'copy',
        '-preset', 'fast',
        str(output_path)
    ]

    try:
        if callback:
            callback(f"🔥 开始烧录：{Path(video_path).name}")

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='ignore'
        )

        for line in process.stderr:
            if callback and 'time=' in line:
                time_match = re.search(r'time=(\d+:\d+:\d+\.\d+)', line)
                if time_match:
                    callback(f"   进度：{time_match.group(1)}")

        process.wait()

        if process.returncode == 0:
            if callback:
                callback(f"✅ 烧录完成：{Path(output_path).name}")
            return True
        else:
            if callback:
                callback(f"❌ 烧录失败：返回码 {process.returncode}")
            return False

    except Exception as e:
        if callback:
            callback(f"❌ 烧录错误：{e}")
        return False


# ==================== 主程序 ====================
def main():
    root = tk.Tk()
    app = SubtitleGeneratorGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()