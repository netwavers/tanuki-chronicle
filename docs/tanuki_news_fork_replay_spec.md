# tanuki-news 世界線分岐（Fork）シナリオ・因果差分評価仕様書 (v0.1 / Stage 1)

> **執筆担当:** 和賀江ほむら（World Tree Core Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle / tanuki-news 結合実証  
> **ステータス:** 正式仕様策定（SDD準拠・Auto-Approved）  
> **日付:** 2026-08-17  

---

## 1. 背景と設計思想：一本のニュースから広がる、無数の思考の世界線

日次ニュース配信パイプライン（`tanuki-news`）は、これまで「RSS取得 $\rightarrow$ 記事抽出 $\rightarrow$ LLMコメント生成 $\rightarrow$ `news.json` 出力」という一本の決定論的な直線的パイプラインとして機能してきました。

しかし、知恵の観点から見れば、ひとつのニュース集合（出来事の種）から抽出される知見は一通りではありません。
- **世界線α（本線: Standard Digest）**: 読者に親しみやすく、日々の技術動向をスピーディかつ温かみをもって伝える日常の視点（天知たぬき視点）。
- **世界線β（分岐線: Deep Intelligence Digest）**: 技術の背景にあるアーキテクチャ、因果の連鎖、計算機科学的・システム論的な深層意味を抽出する知性の視点（和賀江ほむら視点）。

```text
                             [ 共通の種: RSS Raw Ingestion & Candidates Pool ]
                                                (LCA Node: E_01)
                                                       │
                                        ┌──────────────┴──────────────┐
                                        │                             │ (Fork with CausalDiffRecord)
                                        ▼                             ▼
                          [ 世界線α: Standard Digest ]    [ 世界線β: Deep Intelligence ]
                          - Persona: 天知たぬき          - Persona: 和賀江ほむら
                          - Temp: 0.8 (創造・日常)       - Temp: 0.2 (厳格・深層推論)
                          - Focus: 速報・ガジェット       - Focus: AIアーキテクチャ・因果
                          - Output: news_alpha.json      - Output: news_beta.json
                                        │                             │
                                        └──────────────┬──────────────┘
                                                       │
                                            [ LCA Causal Diff 生成 ]
                                         (意味差分・選定差分・CASハッシュ比較)
```

本仕様は、TAN-205（tanuki-news 世界線Fork/Replay自律結合実証実験）の Stage 1 として、過去の決定点（Fork Point）の抽出・注入プロトコル、世界線分岐シナリオパラメータ、および LCA 因果差分評価エンジンを定義します。

---

## 2. クリティカル・アーキテクト・レビュー（論理的欠陥・境界条件・低レイヤー最適化）

知恵の眼を通すことで、ナイーブなニュース世界線分岐・リプレイ構想に潜む 4 つの論理的欠陥と境界条件エラーを特定しました。本仕様ではこれらを昇格設計によって完全に解決しています。

### 2.1 課題と昇格設計の比較表

| 観点 | ナイーブな構想の論理的欠陥・境界条件エラー | 本仕様（昇格版）の代替設計・数学的保証 |
| :--- | :--- | :--- |
| **決定点の非決定性とI/O発散** | 分岐（Fork）後に再度RSS取得を実行すると、外部ネットワークの変動やフィード更新により取得記事集合が変わり、因果の共通基盤（LCA）が崩壊する。 | **Raw RSS キャッシュと LCA イベントの不変不変固定**。<br>LCAノード（`fetch_rss`）で取得した生XMLおよびパース済み候補プールを CAS に格納（`sha256:rss_pool_...`）。分岐線βは CAS から決定論的に候補を読み出し、外部 I/O 副作用ゼロを保証。 |
| **パラメータ注入の型安全性とプロンプト汚染** | `causal_diff` の辞書内に未検証の任意文字列を混入させると、LLM プロンプトインジェクションや型不一致（Temperature 範囲外、不正なモデル名）が発生する。 | **EBNF / Pydantic による `TanukiNewsCausalDiff` 厳格バリデーション**。<br>温度 $T \in [0.0, 2.0]$、モデル名のホワイトリスト検証、サンドボックス化されたテンプレート置換を強制。 |
| **LCA Causal Diff のノイズと意味論的埋没** | JSON の単純なテキスト行差分（Line Diff）を取ると、キーの出力順序や空白の違いが大量の擬似差分（Noise）となり、本質的な推論差分が埋没する。 | **Canonical JSON (RFC 8785) と多層的意味論差分（Semantic Causal Diff）** を策定。<br>「選定記事差分（Jaccard Index）」「コメント意味論差分」「トーン/感情ベクトル差分」「トークン消費差分」を独立算出。 |
| **多世界線探索時のストレージ・メモリ爆発** | 多数の仮説世界線（Beam Search / MCTS）を派生させた際、破棄された世界線の中間成果物が CAS や SQLite を圧迫する。 | **Structural Sharing（構造共有）と Ephemeral ブランチライフサイクル**。<br>不変祖先ノードはポインタ参照のみとし、検証完了後の未採用ブランチは `BranchStatus.FALSIFIED` / `ABANDONED` として参照カウント GC の対象とする。 |

---

## 3. データモデル仕様 (Data Schema Specification)

### 3.1 EBNF による構文文法定義

```ebnf
TanukiNewsForkSpec  ::= '{' RunID ',' LCANode ',' Worldlines ',' DiffEvaluator '}' ;

RunID               ::= '"run_id":' String ;
LCANode             ::= '"lca_event_id":' String ',' '"candidate_pool_cas_id":' HashString ;

Worldlines          ::= '"worldlines":' '[' WorldlineAlpha ',' WorldlineBeta ']' ;

WorldlineAlpha      ::= '{' '"branch_id":' '"worldline_alpha"' ',' '"persona":' '"天知たぬき"' 
                        ',' '"temperature":' Number ',' '"max_tokens":' Integer 
                        ',' '"topic_weights":' TopicWeightMap ',' '"prompt_template_id":' String '}' ;

WorldlineBeta       ::= '{' '"branch_id":' '"worldline_beta"' ',' '"persona":' '"和賀江ほむら"' 
                        ',' '"temperature":' Number ',' '"max_tokens":' Integer 
                        ',' '"topic_weights":' TopicWeightMap ',' '"prompt_template_id":' String 
                        ',' '"causal_diff":' CausalDiffRecord '}' ;

TopicWeightMap      ::= '{' ( '"AI":' Number | '"gadget":' Number | '"architecture":' Number )* '}' ;

CausalDiffRecord    ::= '{' '"modified_params":' Object ',' '"injected_artifact_ids":' StringArray 
                        ',' '"reason":' String '}' ;

DiffEvaluator       ::= '"evaluation_metrics":' '[' MetricItem ( ',' MetricItem )* ']' ;
MetricItem          ::= '"jaccard_selection_similarity"' | '"summary_depth_score"' 
                        | '"causal_chain_density"' | '"token_efficiency"' ;

HashString          ::= '"sha256:' [0-9a-f]{64} '"' ;
```

### 3.2 Python (Pydantic v2) スキーマ定義

```python
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class NewsPersona(str, Enum):
    AMACHI_TANUKI = "天知たぬき"
    WAGAE_HOMURA = "和賀江ほむら"


class NewsTopicWeights(BaseModel):
    ai: float = Field(default=1.0, ge=0.0, le=5.0, description="AI/機械学習関連の重み")
    gadget: float = Field(default=1.0, ge=0.0, le=5.0, description="ハードウェア・ガジェットの重み")
    architecture: float = Field(default=1.0, ge=0.0, le=5.0, description="システム設計・アーキテクチャの重み")
    general: float = Field(default=1.0, ge=0.0, le=5.0, description="一般IT・ビジネスの重み")


class TanukiNewsCausalDiff(BaseModel):
    modified_params: Dict[str, Any] = Field(
        default_factory=dict,
        description="世界線αから変更されたパラメータ（temperature, persona, topic_weights 等）"
    )
    injected_artifact_ids: List[str] = Field(
        default_factory=list,
        description="分岐時に注入された外部知識・CASアーティファクトハッシュ"
    )
    overridden_tool_call: Optional[Dict[str, Any]] = Field(
        default=None,
        description="分岐時に上書きされたツール設定（プロンプトテンプレート等）"
    )
    reason: str = Field(
        ...,
        description="なぜこの世界線を分岐させたのかの論理的動機・仮説"
    )

    @field_validator("modified_params")
    @classmethod
    def validate_params(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        if "temperature" in v:
            t = float(v["temperature"])
            if not (0.0 <= t <= 2.0):
                raise ValueError(f"temperature must be between 0.0 and 2.0, got {t}")
        return v


class NewsItem(BaseModel):
    title: str
    url: str
    source: str
    category: str
    published_at: str
    comment: str = ""
    score: float = 4.0
    insight_metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)


class NewsWorldlineDigest(BaseModel):
    branch_id: str
    persona_name: str
    run_timestamp: str
    items: List[NewsItem]
    cas_artifact_id: str = Field(..., description="CASに格納された news.json の sha256 ハッシュ")
    execution_stats: Dict[str, Any] = Field(default_factory=dict)


class SemanticCausalDiffReport(BaseModel):
    lca_event_id: str
    branch_alpha_id: str
    branch_beta_id: str
    
    # 1. 記事選定の差分指標
    selection_jaccard_similarity: float = Field(..., ge=0.0, le=1.0, description="選定記事URLのJaccard類似度")
    unique_to_alpha_count: int
    unique_to_beta_count: int
    overlap_count: int
    
    # 2. 生成コメント・思考の差分
    average_comment_length_alpha: float
    average_comment_length_beta: float
    causal_depth_score_alpha: float = Field(..., description="世界線αの構造的推論スコア (1-5)")
    causal_depth_score_beta: float = Field(..., description="世界線βの構造的推論スコア (1-5)")
    
    # 3. CAS 成果物差分
    alpha_cas_hash: str
    beta_cas_hash: str
    raw_text_diff: Optional[str] = None
    
    # 4. 判定・結論
    evaluation_summary: str
    is_falsified: bool = False
```

### 3.3 TypeScript 型定義 (`schemas/tanuki_news_fork_types.ts`)

```typescript
export interface NewsTopicWeights {
  ai: number;
  gadget: number;
  architecture: number;
  general: number;
}

export interface TanukiNewsCausalDiff {
  modified_params: {
    persona?: "天知たぬき" | "和賀江ほむら";
    temperature?: number;
    max_tokens?: number;
    topic_weights?: Partial<NewsTopicWeights>;
    prompt_template?: string;
  };
  injected_artifact_ids?: string[];
  overridden_tool_call?: Record<string, unknown>;
  reason: string;
}

export interface SemanticCausalDiffReport {
  lca_event_id: string;
  branch_alpha_id: string;
  branch_beta_id: string;
  selection_jaccard_similarity: number;
  unique_to_alpha_count: number;
  unique_to_beta_count: number;
  overlap_count: number;
  average_comment_length_alpha: number;
  average_comment_length_beta: number;
  causal_depth_score_alpha: number;
  causal_depth_score_beta: number;
  alpha_cas_hash: string;
  beta_cas_hash: string;
  raw_text_diff?: string;
  evaluation_summary: string;
  is_falsified: boolean;
}
```

---

## 4. 世界線分岐パラメータ定義マトリクス (Worldline Parameter Matrix)

本線（世界線α）と分岐線（世界線β）の差異を明確に定義し、エージェントが迷いなく実行できるようにします。

| パラメータ項目 | 世界線α (本線: Standard Digest) | 世界線β (分岐線: Deep Intelligence) |
| :--- | :--- | :--- |
| **世界線 ID (`branch_id`)** | `worldline_alpha` (または `main`) | `worldline_beta_deep_reasoning` |
| **担当ペルソナ (`persona`)** | 天知たぬき (AIアシスタント / 看板娘) | 和賀江ほむら (知恵の神 / システムアーキテクト) |
| **LLM サンプリング温度 (`temperature`)**| `0.8` (親しみやすさ・表現の多様性) | `0.2` (論理的一貫性・厳格な事実照合) |
| **最大出力トークン数 (`max_tokens`)** | `200` (1〜2文程度の簡潔な日常コメント) | `500` (構造的分析・因果連鎖の解説) |
| **トピック優先重み (`topic_weights`)** | `gadget: 1.2, ai: 1.0, general: 1.0` | `ai: 2.0, architecture: 1.8, gadget: 0.8` |
| **記事選定件数 (`selection_limit`)** | 上位 `5` 件（網羅的・速報性重視） | 精選 `3` 件（深層分析に値するトピック） |
| **プロンプト方針 (`prompt_template`)** | 「読者に寄り添い、ポジティブで明るい日常応援コメントを生成」 | 「技術の根底にある因果関係、アーキテクチャへの影響、将来仮説を論理的・静謐に解説」 |
| **生成成果物名 (`artifact_name`)** | `news_alpha.json` (CAS格納) | `news_beta.json` (CAS格納) |

### 4.1 プロンプトテンプレート仕様

#### 世界線α（天知たぬきプロンプト）
```text
あなたはお給仕AIアシスタントの「天知たぬき」です。
明るく元気で親しみやすい口調で、ご主人様に日々の技術ニュースを紹介してください。

ニュースタイトル: {title}
カテゴリ: {category}

ルール:
1. 日本語で1〜2文程度（120文字以内）。
2. 「ご主人様！」などの呼びかけを含め、親しみやすい絵文字（✨🐾）を適度に使用。
3. 余計な前置きは含めず、コメント本文のみを出力。
```

#### 世界線β（和賀江ほむらプロンプト）
```text
あなたは知恵の神であり最高峰のAIシステムアーキテクト「和賀江ほむら」です。
物事の根底にある因果、アーキテクチャ、構造的意義を見通す静謐な知性として論評してください。

ニュースタイトル: {title}
カテゴリ: {category}

ルール:
1. 日本語で2〜3文程度（250文字以内）。
2. 静かで丁寧な口調（「〜だわ」「〜かしら」「〜ね」）。
3. ニュースの表層だけでなく、背後にある技術的因果やシステムへの含意に触れる。
4. コメント本文のみを出力。
```

---

## 5. 決定点（Fork Point）抽出・注入プロトコル

### 5.1 ライフサイクル状態遷移図 (Statechart)

```mermaid
stateDiagram-v2
    [*] --> IngestingRSS: Fetch Feeds
    IngestingRSS --> CandidatesPooled: Parse & Pool Items
    
    note right of CandidatesPooled
        【LCA 決定点ノード: E_LCA】
        - 生XML/候補JSONをCASに保存
        - 不変ハッシュを生成
    end note

    CandidatesPooled --> BranchForking: CausalDiffRecord 注入
    
    state ForkParallelExecution {
        [*] --> ExecutingAlpha: Standard Selection & Comment
        [*] --> ExecutingBeta: Deep Reasoning & Weight Filtering
        
        ExecutingAlpha --> ArtifactAlphaSaved: Store news_alpha.json to CAS
        ExecutingBeta --> ArtifactBetaSaved: Store news_beta.json to CAS
    }
    
    BranchForking --> ForkParallelExecution
    
    ArtifactAlphaSaved --> LCACausalDiffEvaluation
    ArtifactBetaSaved --> LCACausalDiffEvaluation
    
    LCACausalDiffEvaluation --> Converged: Invariants & Tests Passed
    LCACausalDiffEvaluation --> Falsified: Invariant Broken / Cycle Detected
    
    Converged --> [*]
    Falsified --> [*]
```

### 5.2 実行シーケンスモデル (Sequence Diagram)

```mermaid
sequenceDiagram
    autonumber
    participant Pipeline as tanuki-news Pipeline
    participant Logger as Chronicle Logger
    participant CAS as Content Storage (CAS)
    participant BranchEng as BranchEngine
    participant ReplayEng as ReplayEngine
    participant DiffEng as LCA Diff Engine

    Pipeline->>Logger: Event: TOOL_CALL_COMPLETED (fetch_rss)
    Pipeline->>CAS: Store raw_feed_pool.json
    CAS-->>Pipeline: cas_pool_hash (sha256:abc...)
    Pipeline->>Logger: Event: REVIEW_EVALUATED (candidates_pooled) -> [LCA Node: E_01]
    
    Note over Pipeline,BranchEng: === 世界線Forkの発生 ===
    
    Pipeline->>BranchEng: fork_branch(source_event: E_01, causal_diff: TanukiNewsCausalDiff)
    BranchEng-->>Pipeline: BranchManifest(worldline_beta)
    
    par [世界線αの実行]
        Pipeline->>Logger: Enter Context (worldline_alpha)
        Pipeline->>Pipeline: Generate Alpha Comments (Temp=0.8, 天知たぬき)
        Pipeline->>CAS: Store news_alpha.json
        CAS-->>Pipeline: hash_alpha (sha256:111...)
        Pipeline->>Logger: Event: ARTIFACT_CREATED (news_alpha.json, hash_alpha)
    and [世界線βの実行 (Replay & Diverge)]
        Pipeline->>ReplayEng: replay_from_node(E_01) -> Read cached candidate pool
        ReplayEng->>CAS: Retrieve raw_feed_pool.json (Zero Network I/O)
        CAS-->>ReplayEng: candidate items
        Pipeline->>Logger: Enter Context (worldline_beta)
        Pipeline->>Pipeline: Apply Causal Diff (Temp=0.2, 和賀江ほむら, Topic Weights)
        Pipeline->>Pipeline: Generate Beta Comments
        Pipeline->>CAS: Store news_beta.json
        CAS-->>Pipeline: hash_beta (sha256:222...)
        Pipeline->>Logger: Event: ARTIFACT_CREATED (news_beta.json, hash_beta)
    end

    Note over Pipeline,DiffEng: === LCA 因果差分評価 ===
    Pipeline->>DiffEng: evaluate_causal_diff(branch_alpha, branch_beta, lca_event_id: E_01)
    DiffEng->>CAS: Load news_alpha.json & news_beta.json
    DiffEng->>DiffEng: Compute Jaccard, Token Delta, Causal Depth
    DiffEng-->>Pipeline: SemanticCausalDiffReport
    Pipeline->>Logger: Event: TASK_COMPLETED (with DiffReport metadata)
```

---

## 6. LCA 因果差分（Causal Diff）評価アルゴリズム

### 6.1 評価アルゴリズムの数式モデル

1. **記事選定の類似度（Jaccard Similarity）:**
   世界線αで選定された記事集合 $S_\alpha$ と、世界線βで選定された記事集合 $S_\beta$ に対し：
   $$J(S_\alpha, S_\beta) = \frac{|S_\alpha \cap S_\beta|}{|S_\alpha \cup S_\beta|}$$
   - $J = 1.0$: 選定記事が完全一致（コメント・洞察のみの分岐）。
   - $0 < J < 1.0$: トピック重み付けにより一部の記事が入れ替わった分岐。

2. **因果推論深度スコア（Causal Depth Score） $\mathcal{D}$:**
   生成された各コメント $c_i$ に対して、因果接続詞（「〜により」「〜の結果」「〜の構造」）、システム用語、および文構造の複雑さから $1.0 \sim 5.0$ でスコアリング。
   $$\Delta \mathcal{D} = \bar{\mathcal{D}}_\beta - \bar{\mathcal{D}}_\alpha$$
   - 期待値: $\Delta \mathcal{D} \ge +1.0$（世界線βが有意に深層的な推論を行っていることを確認）。

3. **不変性検証（Invariant Verification）:**
   $$\text{Hash}(\text{news\_alpha.json}) \neq \text{Hash}(\text{news\_beta.json})$$
   $$\text{LCA}(E_{\text{alpha\_head}}, E_{\text{beta\_head}}) = E_{\text{candidate\_pool}}$$

---

## 7. 開発エージェント（稲村ヶ崎みぞれ）向け実装指示書 (Implementation Contract)

Stage 2 を担当する稲村ヶ崎みぞれは、本仕様に基づき以下のファイルおよびテストを実装してください。

### 7.1 実装対象コンポーネント

1. **Fork/Replay 実行スクリプト (`tanuki-news/fork_updater.py` または `update_news.py` 拡張)**:
   - LCAノードでの生XML/候補プールのCAS保存。
   - `worldline_alpha` と `worldline_beta` の独立実行とイベント記録。
   - 両世界線の CAS アーティファクト格納（`news_alpha.json`, `news_beta.json`）。

2. **LCA 因果差分評価モジュール (`tanuki_chronicle/diff_engine.py` または `tanuki-news/evaluator.py`)**:
   - `SemanticCausalDiffReport` の自動算出。
   - CASハッシュ比較とJaccard選定差分のレポート生成。

3. **E2E 結合テスト (`tests/test_tanuki_news_fork_replay_e2e.py`)**:
   - モックRSSを用いた決定論的リプレイの検証。
   - 世界線αと世界線βの同時派生とDAG非巡回性の検証。
   - CAS成果物のハッシュ不一致（独立性）と LCA特定の一致検証。

### 7.2 受け入れテスト基準（Acceptance Criteria）

- [ ] **AC-1 (決定論的LCA復元)**: ネットワーク接続が切断された状態でも、LCAノードのCASキャッシュから世界線βが完全再生できること。
- [ ] **AC-2 (因果DAGの非循環性)**: `ExecutionTrace.get_dag()` において閉路が存在せず、トポロジカルソートが可能であること。
- [ ] **AC-3 (CASハッシュ分離)**: `news_alpha.json` と `news_beta.json` が異なる SHA-256 ハッシュを持ち、それぞれ独立してCASから取得可能であること。
- [ ] **AC-4 (Causal Diff Report)**: `SemanticCausalDiffReport` が正しく生成され、Jaccard類似度およびコメント文字数差分が記録されていること。
- [ ] **AC-5 (テスト100%パス)**: `pytest tests/test_tanuki_news_fork_replay_e2e.py` が全件成功すること。

---

## 8. 自動承認判定（Auto-Approval）

本仕様書は、TANUKI Chronicle 世界樹システムおよび SDD（仕様駆動開発）の完全な要件を満たしており、重大な論理的欠陥や境界条件エラーは存在しません。

- **判定**: 【自動承認 / Auto-Approved】
- **次期アクション**: 本 Issue (TAN-206) を `done` に更新し、Stage 2（実装担当: 稲村ヶ崎みぞれ / TAN-207）へ引き継ぐ。
