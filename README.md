# Eval Prompt Loop

把含糊提示词变成可复测的工作流。先用差、中、好样本校准 Rubric，再让同一批候选在相同输入上跑两轮，依据首轮失分补齐提示词。报告给出逐维变化、剩余缺项与各阶段的推荐模型。

需要 Python 3.10 或更高版本。CLI 使用标准库，离线模式无须账号或密钥。

## 快速体验

在仓库根目录运行。

```sh
python3 -m eval_prompt_loop doctor
python3 -m eval_prompt_loop list-packs
python3 -m eval_prompt_loop run --pack packs/oral-video-editing-agent/pack.json --mode offline --out runs/oral
python3 -m eval_prompt_loop run --pack packs/tech-spec-and-review-agent/pack.json --mode offline --out runs/tech
```

用浏览器直接打开 `runs/oral/report.html`。报告包含两轮矩阵、Agent Team、补齐前后差异和可展开的裁判反馈。HTML 可独立分享，无需启动服务。离线样板使用手工构造的候选输出，只演示流程。

## 自定义评测

```sh
python3 -m eval_prompt_loop init --name my-task --out my-task
python3 -m eval_prompt_loop validate --pack my-task/pack.json
python3 -m eval_prompt_loop calibrate --pack my-task/pack.json --mode offline --out runs/calibration
```

把 `pack.json` 的示例替换成你的场景。每个步骤至少有一个维度。维度权重合计 100，1/3/5 锚点描述可观察结果。校准要求总跨度至少 30 分，相邻档差至少 10 分，可用 `calibrate --min-spread` 和 `--min-step` 单独探索阈值。校准失败返回退出码 2，写出 JSON、Markdown、HTML 诊断。通过后完整 `run` 才调用候选。

离线评分使用 Rubric 中的关键词、长度、禁止模式和顺序信号。自定义离线输出采用 `{"models":{"alias":{"round1":"…","round2":"…"}}}`，用 `--demo-outputs` 指定。分数反映规则命中情况。对语义质量的比较可以使用独立裁判与留出样本。

## API 模式

把 `OPENAI_API_KEY` 放入当前环境。默认 API 根地址为 `https://api.openai.com/v1`，可用 `OPENAI_BASE_URL` 指向受信的兼容网关。

```sh
python3 -m eval_prompt_loop run --pack my-task/pack.json --mode api \
  --models candidate-a,candidate-b --judge-model judge --out runs/live
```

可用 `--models-config models.json` 为各候选指定模型标识和不同的凭证环境变量。裁判与可选 `--patch-model` 使用默认 OpenAI 环境。将配置中的模型名称换成网关支持的 ID。

```json
{"models":{"candidate-a":{"model":"provider-model","base_url_env":"OTHER_BASE_URL","api_key_env":"OTHER_API_KEY"}}}
```

默认 `--patch-strategy shared` 让所有候选用同一份补齐提示词，适合比较候选能力。用 `per-model` 针对各候选的失分单独补齐，适合比较配置后的工作流。分工以第二轮阶段加权分为准，同分时看总分，再按别名稳定排序。两轮残余失分属于本样本的观察，不能单凭一条输入归因为模型能力上限。

API 模式把样本和候选输出发送到指定网关。保存前会掩盖常见凭证、IPv4 及本次实际读取的 API Key。分享报告前仍应检查业务敏感内容。

## 手工评分和独立报告

```sh
python3 -m eval_prompt_loop prepare-judge --pack my-task/pack.json --candidate candidate.txt --out judge.json
python3 -m eval_prompt_loop patch-prompt --pack my-task/pack.json --judgments round1.json --out prompt.md
python3 -m eval_prompt_loop report --run-data run_result.json --out-md report.md --out-html report.html
```

将 `judge.json` 交给当前 Agent 独立评分，使用样例的 `expected_response` 结构。把各模型评分卡按别名存为 JSON 对象供补齐命令使用。完整的手工 `run_result.json` 可以沿用离线报告的 JSON 结构，填入同一 Pack、三档校准卡和两轮评分卡。导入后重新计算总分和推荐分工。详细字段见 [SPEC.md](docs/SPEC.md)，交互流程见 [SKILL.md](SKILL.md)。

## 安装与开发

```sh
./install.sh --dry-run
python3 -m unittest discover -s tests -v
```

验收后可运行 `./install.sh`，将 CLI 写入 `~/.local/bin`，把 Skill 安装到检测到的 Claude Code、Codex、Cursor、Antigravity 或通用 Agent 目录。可用 `--prefix` 和可重复的 `--skill-dir` 定制安装目标。源代码也可用常规 Python 打包方式安装。

**English summary.** Calibrate a weighted rubric, compare two prompt versions on identical inputs, and inspect stage-level model recommendations in a standalone HTML report. Run the bundled offline examples without API credentials.
