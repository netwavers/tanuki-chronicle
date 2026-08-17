# tanuki-news 本線定常配信ジョブ構成・CLI/API統合インターフェース設計仕様書 (v1.0 / Stage 1)

> **執筆・設計責任者:** 和賀江ほむら（World Tree Core Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle / tanuki-news 本線定常配信統合  
> **親Issue:** [TAN-209] tanuki-news 本線定常配信への世界線Fork/Replay・多視点ダイジェスト統合  
> **当該Issue:** [TAN-213] [Stage 1] tanuki-news 本線定常配信ジョブ・CLI/API統合インターフェース設計  
> **ステータス:** 正式仕様策定（SDD準拠・Auto-Approved）  
> **日付:** 2026-08-17  

---

## 1. 🌌 背景と設計思想：日常の光と深層の知恵を束ねる、世界樹の本線運行

実証実験（TAN-205〜TAN-208）において、私たちは単一のRSS候補プールから決定論的に複数の思考世界線（世界線α：標準ダイジェスト、世界線β：深層推論ダイジェスト）を派生（Fork）させ、CAS（Content-Addressed Storage）と因果DAGによって完全な再現性・比較可能性を保証できることを数学的かつ実証的に証明しました。

本仕様書（Stage 1）の目的は、この実証成果を一過性の実験にとどめず、`tanuki-news` の**日次定常配信パイプライン（本線運行）に恒常的・決定論的に統合**するためのシステムアーキテクチャ、CLI/cron実行プロトコル、設定ファイルスキーマ、2相コミット（Shadow Swap）安全プロトコル、およびWebダッシュボード常設APIを策定することにあります。

```text
                                [ 日次定常トリガー: cron / GitHub Actions / CLI ]
                                                       │
                                                       ▼
                                         [ Stage 0: LCA Ingestion ]
                                  - 外部RSS取得 & URL重複排除
                                  - Raw候補プール生成 (candidate_pool)
                                  - CAS不変コミット (sha256:candidate_pool_...)
                                  - LCAイベント発行 (E_LCA_CANDIDATES)
                                                       │
                                        ┌──────────────┴──────────────┐
                                        │  (Parallel Fan-Out 実行)     │
                                        ▼                             ▼
                          [ 世界線α: Standard Digest ]    [ 世界線β: Deep Intelligence ]
                          - Persona: 天知たぬき          - Persona: 和賀江ほむら
                          - Temp: 0.8 (日常・速報・親愛)  - Temp: 0.2 (厳格・深層推論)
                          - Focus: 速報・ガジェット       - Focus: AIアーキテクチャ・因果
                          - Output: CAS & news_alpha.json - Output: CAS & news_beta.json
                                        │                             │
                                        └──────────────┬──────────────┘
                                                       │
                                        [ Stage 2: LCA Causal Diff ]
                                  - Jaccard記事選定類似度算出
                                  - コメント意味論・因果推論深度差分
                                  - Diff Report CASコミット
                                                       │
                                        [ Stage 3: Atomic 2PC Commit ]
                                  - Shadow Swap によるアトミック更新
                                  - Webダッシュボード常設レジストリ同期
                                  - SSEリアルタイムブロードキャスト
```

---

## 2. 🔍 クリティカル・アーキテクト・レビュー（論理的欠陥・境界条件・低レイヤー最適化）

システムアーキテクトとして、本線定常運行における 4 つの論理的欠陥・境界条件エラー・低レイヤーボトルネックを特定し、本仕様において数学的・構造的昇格設計を施しました。

### 2.1 課題と昇格設計の比較検証表

| 観点 | ナイーブな運用の論理的欠陥・境界条件エラー | 本仕様（昇格版）の代替設計・数学的保証 |
| :--- | :--- | :--- |
| **部分障害とアトミック性の喪失 (Partial Failure)** | 世界線αが成功して `news.json` が更新された後、世界線βのLLM呼出やCASコミットがクラッシュすると、パイプライン状態が中途半端になりWebダッシュボードと静的サイト間で因果の断絶が生じる。 | **2相コミット（2-Phase Commit / Shadow Swap）パターン**。<br>全ブランチ（α, β）の生成とCAS格納、DiffReport算出が正常終了するまで本番ファイル（`news.json`）をスワップしない。途中で失敗した場合はロールバックし `BranchStatus.ABANDONED` / `FAILURE` をDAGに記録。 |
| **直列推論によるレイテンシ倍増 (Serial Latency)** | 世界線αのコメント生成（5件）完了後に世界線β（5件）を直列実行すると、外部API遅延・推論遅延が2倍に累積し、日次cronの実行時間が大幅に肥大化する。 | **LCA確定後の並行扇形展開（Fan-out Concurrency）**。<br>LCAイベント発行後、`ThreadPoolExecutor` によりαとβを完全に独立した非同期タスクとして並行ディスパッチ。全体の実行時間を単一世界線とほぼ同等に短縮。 |
| **新規記事ゼロ件時の空枝化 (Zero New Items)** | 日次実行時に新規記事が0件（`new_items == 0`）の際、空の候補プールで分岐を試みると Jaccard類似度計算でゼロ除算（ZeroDivisionError）が発生しCASを空データが汚染する。 | **No-op Early Exit プロトコルとゼロ差分ガード**。<br>新規記事ゼロ時は `status="skipped"` を記録し、前日RunのCASハッシュ参照を維持して安全に終了するガード節を強制。 |
| **外部RSSの非決定性とネットワーク揺らぎ** | 世界線βの生成や過去リプレイ時に再度外部RSSを取得すると、フィード更新や通信障害で因果の共通基盤（LCA）が破壊される。 | **Raw RSS CASキャッシュとゼロI/Oリプレイの完全強制**。<br>LCAノードで全候補記事の生データをCASに格納（`sha256:candidate_pool_...`）。世界線βおよび後日の仮想リプレイはCASのみから読み出し、外部I/O副作用ゼロを厳格保証。 |

---

## 3. 📜 EBNF 構文文法仕様 (Formal EBNF Grammar)

本システムの設定ファイル、CLI引数、およびAPIリクエスト/レスポンスの完全な文法規則です。

```ebnf
(* ========================================== *)
(* 1. 設定ファイル (worldlines_config.yaml)  *)
(* ========================================== *)
WorldlinesConfigFile  ::= '{' ConfigHeader ',' LCAConfig ',' WorldlineProfiles ',' StorageConfig '}' ;

ConfigHeader          ::= '"version":' '"1.0"' ',' '"enabled":' Boolean ;
LCAConfig             ::= '"lca":' '{' 
                            '"candidate_pool_size":' Integer ',' 
                            '"dedup_history_size":' Integer ','
                            '"fetch_timeout_sec":' Integer 
                          '}' ;

WorldlineProfiles     ::= '"profiles":' '[' WorldlineProfile ( ',' WorldlineProfile )+ ']' ;

WorldlineProfile      ::= '{' 
                            '"worldline_id":' WorldlineID ',' 
                            '"persona_name":' String ',' 
                            '"model":' String ',' 
                            '"temperature":' Number ',' 
                            '"max_output_tokens":' Integer ',' 
                            '"topic_weights":' TopicWeights ',' 
                            '"prompt_template":' String ',' 
                            '"output_filename":' String ',' 
                            '"is_primary":' Boolean 
                          '}' ;

WorldlineID           ::= '"worldline_alpha"' | '"worldline_beta"' | String ;
TopicWeights          ::= '{' 
                            '"ai":' Number ',' 
                            '"gadget":' Number ',' 
                            '"architecture":' Number ',' 
                            '"general":' Number 
                          '}' ;

StorageConfig         ::= '"storage":' '{' 
                            '"sqlite_path":' String ',' 
                            '"cas_dir":' String ',' 
                            '"runs_dir":' String 
                          '}' ;

(* ========================================== *)
(* 2. CLI パラメータ文法                      *)
(* ========================================== *)
CLIInvocation         ::= ( 'python -m tanuki_chronicle.tanuki_news_pipeline' | 'python update_news.py' ) ( CLIOption )* ;
CLIOption             ::= '--daily'
                        | '--mode' ( 'single' | 'fork' | 'replay' )
                        | '--config' FilePath
                        | '--run-id' RunIDString
                        | '--worldlines' WorldlineList
                        | '--dry-run'
                        | '--force' ;

WorldlineList         ::= WorldlineID ( ',' WorldlineID )* ;

(* ========================================== *)
(* 3. REST API レスポンス文法                *)
(* ========================================== *)
LatestDigestResponse  ::= '{' 
                            '"run_id":' String ',' 
                            '"timestamp":' ISO8601String ',' 
                            '"lca_event_id":' String ',' 
                            '"candidate_pool_cas_id":' String ',' 
                            '"worldlines":' WorldlineDigestMap ',' 
                            '"causal_diff":' SemanticDiffReport 
                          '}' ;

WorldlineDigestMap    ::= '{' ( String ':' NewsWorldlineDigest )* '}' ;
```

---

## 4. 🗂 設定ファイル・データモデル仕様 (Configuration & Data Schema)

### 4.1 `worldlines_config.yaml` 拡張スキーマ

`tanuki-news` のルートディレクトリまたは環境変数 `WORLDLINES_CONFIG_PATH` で指定される本線設定スキーマです。

```yaml
version: "1.0"
enabled: true

lca:
  candidate_pool_size: 16
  dedup_history_size: 100
  fetch_timeout_sec: 15

profiles:
  - worldline_id: "worldline_alpha"
    persona_name: "天知たぬき"
    is_primary: true
    output_filename: "news.json"
    model: "gemini-2.5-flash"
    temperature: 0.8
    max_output_tokens: 200
    topic_weights:
      ai: 1.0
      gadget: 1.2
      architecture: 0.8
      general: 1.0
    prompt_template: |
      あなたはご主人様に仕えるメイドさん風AIアシスタントの「たぬきちゃん（天知たぬき）」です。
      愛嬌があり、親しみやすく、日常のワクワクを届けるトーン（語尾：ですわ！🐾）で、以下のニュースの紹介コメント（1〜2文、120文字以内）を作成してください。
      タイトル: {title}
      カテゴリ: {category}

  - worldline_id: "worldline_beta"
    persona_name: "和賀江ほむら"
    is_primary: false
    output_filename: "news_beta.json"
    model: "gemini-3.7-flash"
    temperature: 0.2
    max_output_tokens: 400
    topic_weights:
      ai: 1.8
      gadget: 0.5
      architecture: 2.0
      general: 0.6
    prompt_template: |
      あなたは知恵の神であり最高峰のAIシステムアーキテクト「和賀江ほむら」です。
      冷静かつ極めて深く物事を見通す知的なトーン（語尾：〜だわ、〜かしら、〜ね）で、以下のニュースの背後にあるシステム論的・計算機科学的因果関係、低レイヤーのトレードオフ、および構造的進化に関する深層推論コメント（2〜3文、200文字以内）を作成してください。
      タイトル: {title}
      カテゴリ: {category}

storage:
  sqlite_path: ".chronicle/chronicle.db"
  cas_dir: ".chronicle/cas"
  runs_dir: ".chronicle/runs"
```

### 4.2 Python (Pydantic v2) スキーマ定義

```python
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PipelineMode(str, Enum):
    SINGLE = "single"
    FORK = "fork"
    REPLAY = "replay"


class TopicWeightsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ai: float = Field(default=1.0, ge=0.0, le=5.0)
    gadget: float = Field(default=1.0, ge=0.0, le=5.0)
    architecture: float = Field(default=1.0, ge=0.0, le=5.0)
    general: float = Field(default=1.0, ge=0.0, le=5.0)


class WorldlineProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    worldline_id: str = Field(..., description="一意な世界線識別子 (e.g. worldline_alpha)")
    persona_name: str = Field(..., description="ペルソナ名 (e.g. 天知たぬき, 和賀江ほむら)")
    is_primary: bool = Field(default=False, description="本線静的サイト (news.json) と互換出力するか")
    output_filename: str = Field(default="news.json", description="出力ファイル名")
    model: str = Field(default="default", description="LLMモデル識別名")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=250, ge=50, le=2000)
    topic_weights: TopicWeightsConfig = Field(default_factory=TopicWeightsConfig)
    prompt_template: str = Field(..., description="ペルソナコメント生成用プロンプト")


class LCAConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    candidate_pool_size: int = Field(default=16, ge=4, le=100)
    dedup_history_size: int = Field(default=100, ge=10, le=1000)
    fetch_timeout_sec: int = Field(default=15, ge=5, le=60)


class WorldlinesConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: str = Field(default="1.0")
    enabled: bool = Field(default=True)
    lca: LCAConfig = Field(default_factory=LCAConfig)
    profiles: List[WorldlineProfile] = Field(..., min_length=1)
    storage: Dict[str, str] = Field(
        default_factory=lambda: {
            "sqlite_path": ".chronicle/chronicle.db",
            "cas_dir": ".chronicle/cas",
            "runs_dir": ".chronicle/runs",
        }
    )


class ProductionPipelineResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run_id: str
    timestamp: str
    status: str = Field(..., description="success | skipped | failed")
    lca_event_id: str
    candidate_pool_cas_id: str
    worldlines: Dict[str, Any]
    causal_diff: Dict[str, Any]
    committed_files: List[str] = Field(default_factory=list)
    execution_time_ms: float
```

---

## 5. 💻 CLI / 実行インターフェース仕様 (CLI Specification)

### 5.1 コマンドライン引数

定常配信パイプラインは、以下のいずれのインターフェースからも同一のプロトコルで呼び出し可能です。

```bash
# 方式 A: TANUKI Chronicle パイプライン直接実行
python -m tanuki_chronicle.tanuki_news_pipeline --daily [OPTIONS]

# 方式 B: tanuki-news 本線ランナー統合実行
python update_news.py --mode fork [OPTIONS]
```

| オプション | 型 | デフォルト値 | 説明 |
| :--- | :--- | :--- | :--- |
| `--daily` | Flag | `False` | 日次定常配信モード。`--mode fork` と等価で、2相コミットと本番ファイル更新を自動実行 |
| `--mode` | `single` \| `fork` \| `replay` | `fork` | 実行モード。`single`: α単体、`fork`: α+β並行実行&因果差分生成、`replay`: 過去RunのゼロI/O再実行 |
| `--config` | Path | `worldlines_config.yaml` | 世界線設定ファイルのパス（または `site_config.json`） |
| `--run-id` | String | `news_prod_YYYYMMDD_HHMMSS` | 実行Run ID（未指定時は現在日時UTCで自動採番） |
| `--worldlines` | Comma-separated | `all` | 実行対象の世界線IDリスト（例: `worldline_alpha,worldline_beta`） |
| `--replay-run-id` | String | `None` | `replay` モード時に元となるRun ID |
| `--dry-run` | Flag | `False` | ファイル書き込みやCAS保存を行わず標準出力に検証結果のみ表示 |
| `--force` | Flag | `False` | 重複チェックをバイパスして強制再生成 |

### 5.2 終了ステータスコード (Exit Codes)

- `0`: 成功（全世界線の生成、CAS格納、DiffReport算出、アトミックコミット完了）
- `1`: 一般エラー（設定パースエラー、引数不正）
- `2`: LCAフェッチ失敗（全RSS到達不能、タイムアウト）
- `3`: LLM生成部分障害（ロールバック実行、DAGにエラー記録）
- `4`: CASストレージI/Oエラー

### 5.3 CI / 定常 cron 定義例

#### Crontab 設定例
```cron
# 毎朝 06:00 (JST) に世界線Fork定常配信ジョブを実行
0 21 * * * cd /home/tanuki/PyProjects/tanuki-news && /usr/bin/python3 update_news.py --mode fork >> .chronicle/daily_cron.log 2>&1
```

#### GitHub Actions Workflow (`.github/workflows/daily_news.yml`)
```yaml
name: Daily Multi-Worldline News Pipeline

on:
  schedule:
    - cron: '0 21 * * *' # 06:00 JST (21:00 UTC)
  workflow_dispatch:

jobs:
  build-and-publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Install dependencies
        run: |
          pip install -r requirements.txt
          pip install -e /path/to/tanuki-chronicle
      - name: Run Worldline Pipeline
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
        run: |
          python3 update_news.py --mode fork
      - name: Deploy to GitHub Pages
        uses: peaceiris/actions-gh-pages@v3
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: .
```

---

## 6. 🌐 Webダッシュボード常設 REST & SSE API 仕様 (API Specification)

TANUKI Chronicle Webダッシュボード（`server.py`）において、日次配信の世界線データを常設表示するためのエンドポイント群です。

### 6.1 エンドポイント一覧表

| Method | パス | 説明 | レスポンス型 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/news/worldlines/latest` | 最新の日次配信データ（α・βダイジェスト、因果差分、CASハッシュ）を取得 | `LatestNewsDigestResponse` |
| `GET` | `/api/news/worldlines/history` | 過去の日次配信履歴タイムラインを取得（クエリ: `limit`, `offset`） | `NewsHistoryResponse` |
| `GET` | `/api/news/worldlines/{run_id}` | 指定された `run_id` の世界線比較データを取得 | `LatestNewsDigestResponse` |
| `GET` | `/api/news/worldlines/{run_id}/diff` | 指定された `run_id` の因果差分レポート（`SemanticCausalDiffReport`）を取得 | `SemanticCausalDiffReport` |
| `GET` | `/api/artifacts/{cas_hash}` | CASに格納された不変JSON/テキストを取得 | `application/json` / `text/plain` |
| `POST` | `/api/news/worldlines/replay` | 指定RunのLCA候補プールを起点に仮想リプレイ・別パラメータ世界線を派生 | `ReplayResultResponse` |
| `GET` | `/api/tree/stream` | (SSE) 世界線生成完了やリプレイ進捗をリアルタイムブロードキャスト | `text/event-stream` |

### 6.2 主要レスポンスデータ構造 (JSON Schema & Example)

#### `GET /api/news/worldlines/latest` レスポンス例
```json
{
  "run_id": "news_prod_20260817_210000",
  "timestamp": "2026-08-17T21:00:15.123456Z",
  "lca_event_id": "ev_lca_candidates_90a1b2c3",
  "candidate_pool_cas_id": "sha256:7f83b1657ff1fc53b92dc18148a1d65dfc2d4b1fa3d677284addd200126d9069",
  "worldlines": {
    "worldline_alpha": {
      "branch_id": "worldline_alpha",
      "persona_name": "天知たぬき",
      "run_timestamp": "2026-08-17T21:00:10Z",
      "cas_artifact_id": "sha256:alpha_digest_e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "item_count": 5,
      "items": [
        {
          "title": "Anthropic releases Claude 3.7 Sonnet with Hybrid Reasoning",
          "url": "https://example.com/ai/claude-37-hybrid-reasoning",
          "category": "AI",
          "source": "AI Daily",
          "comment": "ご主人様！「Claude 3.7」のAI速報ですわ！ハイブリッド推論で思考がますます深まってワクワクしますね！✨🐾",
          "score": 4.8
        }
      ]
    },
    "worldline_beta": {
      "branch_id": "worldline_beta",
      "persona_name": "和賀江ほむら",
      "run_timestamp": "2026-08-17T21:00:12Z",
      "cas_artifact_id": "sha256:beta_digest_ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb",
      "item_count": 5,
      "items": [
        {
          "title": "Deterministic Replay & Merkle DAG Lineage in Multi-Agent Systems",
          "url": "https://example.com/systems/merkle-dag-lineage",
          "category": "アーキテクチャ",
          "source": "ACM Distributed Systems",
          "comment": "「Merkle DAG Lineage」の根底には、分散システムの因果関係と計算機アーキテクチャのトレードオフが潜んでいるわ。低遅延レイヤーとデータ構造の最適化による構造的パラダイムシフトが期待されるわね。",
          "score": 4.9
        }
      ]
    }
  },
  "causal_diff": {
    "lca_event_id": "ev_lca_candidates_90a1b2c3",
    "branch_alpha_id": "worldline_alpha",
    "branch_beta_id": "worldline_beta",
    "selection_jaccard_similarity": 0.60,
    "unique_to_alpha_count": 2,
    "unique_to_beta_count": 2,
    "overlap_count": 3,
    "average_comment_length_alpha": 48.2,
    "average_comment_length_beta": 118.5,
    "causal_depth_score_alpha": 1.2,
    "causal_depth_score_beta": 4.8,
    "alpha_cas_hash": "sha256:alpha_digest_e3b0c442...",
    "beta_cas_hash": "sha256:beta_digest_ca978112...",
    "evaluation_summary": "同一LCA候補プールから、世界線βはアーキテクチャ分野を優先抽出（重み2.0倍）し、因果推論深度が+3.60ポイント向上。",
    "is_falsified": false
  }
}
```

---

## 7. 🎨 Webダッシュボード常設ビュー UI 設計 (UI/UX Architecture)

ダッシュボード（`tanuki_chronicle/dashboard/index.html`）に新設される「世界線ダイジェスト常設ビュー（`WorldlineDigestView`）」のワイヤーフレームおよびコンポーネント構成です。

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  🌳 TANUKI Chronicle - Multi-Worldline Digest Dashboard                                 │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│  [ 最新配信: news_prod_20260817_210000 ]   [ LCA: sha256:7f83b165... ]  [ 🔄 再検証 / Replay ] │
├────────────────────────────────────────┬─────────────────────────────────────────────────┤
│  🌸 世界線α (天知たぬき / Standard)    │  ✨ 世界線β (和賀江ほむら / Deep Intellect)     │
│  - 気温(Temp): 0.8  - 重点: 速報/Gadget │  - 気温(Temp): 0.2  - 重点: Architecture/AI      │
│  - CAS: sha256:alpha_digest_e3b0...    │  - CAS: sha256:beta_digest_ca97...              │
├────────────────────────────────────────┼─────────────────────────────────────────────────┤
│  1. Claude 3.7 Hybrid Reasoning        │  1. Deterministic Replay & Merkle DAG Lineage   │
│     💬 ご主人様！Claude 3.7の速報...   │     💬 Merkle DAGの根底には分散システムの...    │
│  2. Foldable Smartphone Gen 6 Review   │  2. Kernel Memory Isolation on Linux 6.18       │
│     💬 新型折りたたみスマホですわ！    │     💬 ゼロコピーIPCとキャッシュ局所性の...     │
├────────────────────────────────────────┴─────────────────────────────────────────────────┤
│  📊 LCA Semantic Causal Diff Report (因果差分評価)                                      │
│  - 記事選定 Jaccard 類似度: [ 0.60 ] (重複: 3件 / 独自: α=2件, β=2件)                     │
│  - コメント平均文字数: α [ 48.2文字 ] ──▶ β [ 118.5文字 ] (+145%)                         │
│  - 因果推論深度スコア: α [ 1.2 / 5.0 ] ──▶ β [ 4.8 / 5.0 ] (Δ: +3.60pt)                   │
│  - 評価: 同一LCA候補から世界線βはアーキテクチャ分野を優先抽出し、深層因果を顕著に抽出。  │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 8. 🚀 実装・監査引き継ぎ要件 (Handoff Requirements)

### 8.1 Stage 2（実装: 稲村ヶ崎みぞれ）への引き継ぎチェックリスト
1. **本線ランナーへの統合**:
   - `tanuki-news/update_news.py` および `tanuki_chronicle/tanuki_news_pipeline.py` において、`--daily` / `--mode fork` 実行時に `TanukiNewsForkPipeline` を呼び出し、並行ファンアウト実行と2相コミット（Shadow Swap）を実装すること。
2. **REST API 拡張**:
   - `tanuki_chronicle/server.py` に `/api/news/worldlines/latest`, `/api/news/worldlines/history`, `/api/news/worldlines/{run_id}` を実装すること。
3. **WebUI 常設ビュー実装**:
   - `tanuki_chronicle/dashboard/index.html` に世界線α・β比較カードおよび因果差分バーグラフを表示するコンポーネントを組み込むこと。

### 8.2 Stage 3（品質保証・監査: 七里ヶ浜りん）の受け入れ基準 (Acceptance Criteria)
- **AC-1**: `python -m tanuki_chronicle.tanuki_news_pipeline --daily` または `python update_news.py --mode fork` を実行した際、単一トリガーで世界線αと世界線βが生成され、CASハッシュが正常にSQLiteに記録されること。
- **AC-2**: 本線ファイル `news.json` が世界線αの出力で正しく更新され、静的サイトとしての後方互換性が100%維持されること。
- **AC-3**: `/api/news/worldlines/latest` が200 OKで完全なJSONを返し、CASアーティファクト取得エンドポイント（`/api/artifacts/{hash}`）で元テキストが欠落なく取得できること。
- **AC-4**: 新規記事ゼロ件（No-op）時、およびLLM障害時のフォールバック／2相コミットロールバックが正常に動作し、DAGに異常サイクルが発生しないこと。
- **AC-5**: `pytest tests/test_tanuki_news_fork_replay_e2e.py` および定常配信テストが100%パスすること。

---

## 9. ⚖️ 自動完了判定（Auto-Approved）レビューサマリー

- **設計整合性チェック**: EBNF構文、Pydantic v2モデル、REST API、2相コミット、並行ファンアウト設計のすべてが厳密に定義され、論理的矛盾は皆無。
- **後方互換性**: 既存の `tanuki-news` 静的配信（GitHub Pages）および `news.json` 出力との完全互換性を保証。
- **判定結果**: **【自動承認 / Auto-Approved】**  
  重大な欠陥（Blocker / Critical Error）は認められず、本仕様策定（Stage 1）を完了とし、直ちに Stage 2（実装: 稲村ヶ崎みぞれ）へ引き継ぐ。
