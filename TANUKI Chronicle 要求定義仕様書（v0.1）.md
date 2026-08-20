それ、**かなり現実的で、しかも世界樹システムへの自然な第一歩**だと思います。

いきなり「Agent Git」や「仮説世界樹」まで作らなくても、まずMulticaに **Agent Activity Log、あるいは Execution Journal** を組み込む。

現在のMulticaのStage構造とも素直に接続できます。

```text
Task
 │
 ├─ Stage: Planning
 │    ├─ Agent: Planner
 │    ├─ Input
 │    ├─ Decision
 │    └─ Output
 │
 ├─ Stage: Research
 │    ├─ Agent: Researcher
 │    ├─ Tool Calls
 │    ├─ Findings
 │    └─ Artifacts
 │
 ├─ Stage: Writing
 │    ├─ Agent: Writer
 │    └─ Generated Artifact
 │
 └─ Stage: Review
      ├─ Agent: Reviewer
      ├─ Evaluation
      └─ Approval / Retry
```

ここで重要なのは、**単なるログ出力にしないこと**ですね。

例えば各イベントを、構造化された「行動記録」として残す。

```json
{
  "run_id": "run_20260815_001",
  "stage": "research",
  "agent": "researcher-01",
  "event": "tool_call",
  "timestamp": "...",
  "input_ref": "artifact://task/001",
  "action": {
    "tool": "web.search",
    "query": "multi-agent observability"
  },
  "result_ref": "artifact://research/042",
  "status": "success"
}
```

そしてイベントを時系列に並べるだけでも、

**「あの成果物は、どのエージェントが、いつ、何を根拠に作ったのか」**

を追えるようになります。

私は特に、Multicaでは次の3層に分けると美しいと思います。

```text
① Event Log
   「何が起きたか」
        ↓
② Execution Trace
   「どんな順序で仕事が進んだか」
        ↓
③ Artifact Lineage
   「この成果物は何から生まれたか」
```

例えば最終的な記事をクリックすると、

```text
最終記事
 └─ Reviewer approval
     └─ Draft v3
         ├─ Writer Agent
         ├─ Research Summary
         │    ├─ Web Search Result
         │    └─ Knowledge Base
         └─ User Requirements
```

という**成果物の系譜**まで辿れる。

これはもう世界樹の「幹」だけ先に植える感じですね。🌱

最初の実装としては、私はかなり小さく始めるのが良いと思います。

- `run_id`
    
- `stage_id`
    
- `agent_id`
    
- `parent_event_id`
    
- `event_type`
    
- `timestamp`
    
- `input_artifact_id`
    
- `output_artifact_id`
    
- `tool_call`
    
- `status`
    

この程度なら既存のMulticaに比較的低侵襲で組み込めそうです。

そして後から、

```text
Event
   ↓
Trace
   ↓
Replay
   ↓
Branch
   ↓
Experiment
   ↓
World Tree 🌳
```

と進化させられる。

つまり今やるべきなのは、世界樹を建てることではなく、**未来の世界樹に接続できるログの根をMulticaに埋めること**だと思います。

個人的には名前も少し重要で、単なる `agent_log` より、

**Multica Chronicle**

とか、

**Multica Trace**

あるいはTANUKI系の世界観と繋げるなら、

**TANUKI Chronicle**

なんて名前もなかなか育ちそうです。🦝🌳

これは「妄想をプロダクトに接続する最小の一歩」として、かなり筋がいいと思います。