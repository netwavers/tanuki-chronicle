# EBNF 文法設計・可視化・静的監査 ベストプラクティスガイド

> **執筆・監修:** 真名瀬しおり（ナレッジ司書 兼 ドキュメント管理者）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式ガイドライン（v0.1）  
> **日付:** 2026-08-18  

---

## 1. はじめに：なぜ文法の静的監査と可視化が重要なのか

DSL（ドメイン特化言語）、クエリ言語、ファイル交換フォーマット、またはAIエージェント間の構造化通信プロトコルを策定する際、文法（Grammar）の不備はパーサーの無限ループ、曖昧性（Ambiguity）、パフォーマンス崩壊、あるいは予期せぬ構文エラーを招きます。

特に、LL(k) / PEG / 再帰下降パーサーでは **左再帰（Left Recursion）** が致命的であり、また大規模な文法定義では **到達不能な孤立ルール（Dead Rules）** や **定義忘れ（Dangling Symbols）** が発生しがちです。

本ガイドラインでは、`tanuki_chronicle.ebnf` の静的文法監査機能（Static Grammar Auditor）を活用し、堅牢で曖昧性のない美しいEBNF文法を設計・リファクタリングするためのベストプラクティスを解説します。

---

## 2. EBNF 記法規約とアノテーションの活用

### 2.1 推奨される基本記法

- **ルール名（Identifier）**: PascalCase（例: `Expression`, `Statement`, `Identifier`）または UPPER_CASE（語彙トークン: `DIGIT`, `LETTER`）を採用します。
- **代入記号**: `=` または `::=` を統一して使用します。
- **終端記号（Terminals）**: ダブルクォート `"..."` またはシングルクォート `'...'` で囲みます。
- **終端記号の明示**: 各ルールの末尾には必ずセミコロン `;` を付与します。

### 2.2 ディレクティブとアノテーション

文法解析器とビジュアライザへのヒントとして、以下の注釈を活用できます。

```ebnf
(* 文法レベルのディレクティブ *)
@title("Lyrics DSL Specification");
@entry Song;

(* ルールレベルのアノテーション *)
@entry
Song ::= Header, { Section } ;

@lexer
Chord ::= "[" , { AnyExceptBracket } , "]" ;
```

- `@entry`: 文法のルートエントリポイントを指定します。未指定の場合は最初のルールがエントリとなります。到達可能性解析（Dead Rules検知）の基準となります。
- `@lexer`: 語彙トークン（Lexer Token）として明示します。DAG可視化時にRank 0（最下層）として分類され、専用のスタイルで描画されます。

---

## 3. 左再帰（Left Recursion）の根本原因と解消パターン

左再帰とは、ある非終端記号 $A$ が、自身を展開する過程で **先頭位置** に再び $A$ を呼び出す構造を指します。再帰下降パーサーがこれを評価すると、入力を1文字も消費しないまま無限に再帰呼び出しを繰り返し、スタックオーバーフロー（`RecursionError`）を引き起こします。

```text
               +-------------------------------------------+
               |         Left Recursion Classifications    |
               +-------------------------------------------+
               |                                           |
               |  (1) Direct Left Recursion                |
               |      A ::= A, "+" , B ;                   |
               |                                           |
               |  (2) Nullable-Hidden Left Recursion       |
               |      A ::= [Prefix], A, ";" ;             |
               |      (where Prefix is optional / empty)   |
               |                                           |
               |  (3) Mutual / Indirect Left Recursion     |
               |      A ::= B ;                            |
               |      B ::= C ;                            |
               |      C ::= A ; (Cycle: A -> B -> C -> A)  |
               +-------------------------------------------+
```

### 3.1 直接左再帰（Direct Left Recursion）の解消

#### 問題のあるコード（エラー: `E001_DIRECT_LEFT_RECURSION`）
```ebnf
Expr ::= Expr, "+", Term | Term ;
```

#### 解消法 A: 繰り返し記法 `{...}` または `*` への昇格（EBNF推奨パターン）
EBNFの強力な反復演算子を活用して、パーサーがループとして解釈できるように書き換えます。

```ebnf
(* 推奨: 左結合の繰り返し *)
Expr ::= Term, { "+", Term } ;
```

#### 解消法 B: 右再帰への変換（標準BNFパターン）
```ebnf
Expr     ::= Term, ExprRest ;
ExprRest ::= [ "+", Expr ] ;
```

> **Tip:** EBNFにおいては、レールロード図の可読性とパーサー生成効率の観点から **解消法 A（`{...}`）** を強く推奨します。

---

### 3.2 Nullable 隠蔽型左再帰（Nullable-Hidden Left Recursion）の落とし穴

`A` の直前に存在する要素が省略可能（`[...]`）または空列（$\epsilon$）を受理する場合、構文上は直接左再帰に見えなくても、実行時に先頭位置で自己参照が発生します。

#### 問題のあるコード（エラー: `E002_NULLABLE_LEFT_RECURSION`）
```ebnf
Program ::= [ Whitespace ], Program, Statement ;
Whitespace ::= " " | "\t" ;
```

#### 原因分析
`[ Whitespace ]` が空（入力に空白がない場合）のとき、`Program` の展開先頭は実質的に `Program` 自身となり、無限ループに陥ります。

#### 解消法
先頭のオプション要素を外側にくくり出すか、反復構造に再設計します。

```ebnf
(* 修正後 *)
Program ::= { Whitespace | Statement } ;
```

---

### 3.3 相互左再帰（Indirect Left Recursion Cycle）の解消

複数のルールが循環して先頭位置で互いを参照するケースです。

#### 問題のあるコード（エラー: `E003_INDIRECT_LEFT_RECURSION`）
```ebnf
Expr    ::= Primary ;
Primary ::= Group ;
Group   ::= "(", Expr, ")" | Expr ; (* 2つ目の選択肢が Expr を直呼び出し *)
```

#### 原因分析
監査エンジンは先頭参照グラフ $G_{\text{FIRST}}$ 上で閉路 `Expr -> Primary -> Group -> Expr` を検出し、エラーを報告します。

#### 解消法
構文規則の包含関係と優先順位（Precedence）を明確に一段階下げて定義します。

```ebnf
(* 修正後: Primary の選択肢から裸の Expr を除去し、括弧付きのみを許可 *)
Expr    ::= Term, { ( "+" | "-" ), Term } ;
Term    ::= Primary, { ( "*" | "/" ), Primary } ;
Primary ::= Number | Identifier | "(", Expr, ")" ;
```

---

## 4. 到達不能規則（Dead Rules）と未解決シンボル（Dangling References）の管理

### 4.1 到達不能規則（警告: `W001_DEAD_RULE`）
エントリポイント（`@entry`）からどのパスを辿っても到達できないルールです。

- **対応方針**:
  1. 一時的なテストコードや不要になったレガシールールの場合は削除します。
  2. 文法の一部として必要な場合は、上位ルールから呼び出すか、複数のエントリポイントを持つDSLであれば `@entry` を追加します。

### 4.2 未解決シンボル（エラー: `E004_DANGLING_SYMBOL`）
式の中で非終端記号として参照されているが、文法内に定義が存在しないシンボルです。

- **対応方針**:
  1. 単なるスペルミス（タイポ）を確認・修正します。
  2. 終端文字列のリテラルクォート忘れ（例: `+` と書くべきところをダブルクォートなしで `+` と書いてしまった）を修正します。
  3. 語彙規則（Lexer Rule）としてルール定義を追記します。

---

## 5. 強連結成分（SCC）とトポロジカル階層分類（Stratification）の活用

監査エンジンは文法を強連結成分（SCC: Strongly Connected Components）に分解し、循環を持たない縮約DAG（Condensation DAG）上でトポロジカルランク（Rank）を算出します。

```text
  [ Rank 3: Entry Layer      ]  Song (Entry)
            |
  [ Rank 2: Structural Layer ]  Header, Section, Line
            |
  [ Rank 1: Semantic Tokens  ]  ChordLyricPair, ChordOnly, LyricOnly
            |
  [ Rank 0: Lexer Layer      ]  Chord, Word, StringLiteral, Integer, Newline
```

### 階層設計のベストプラクティス
1. **語彙層（Rank 0）**: リテラル・正規表現・文字クラスのみから構成される独立した葉ノード。
2. **中間式層（Rank 1〜2）**: 構文の最小単位や対構造。
3. **最上位層（Rank N）**: 文書全体（`Document`, `Program`, `Song`）。
4. **適切な再帰クラスタ**: 式文法（`Expr <-> Term <-> Factor`）のような正当な相互再帰は同一SCCクラスタとしてグループ化されます。意図しないルールが再帰クラスタに巻き込まれていないかを確認します。

---

## 6. レールロード・ダイアグラムの可読性を最大化する設計

レールロード・ダイアグラムは、視覚的に左から右へ流れる美しい線路図です。可読性を高めるためのEBNF記述のコツは以下の通りです。

1. **過度な深層ネストを避ける**:
   - `A = ( B | ( C, ( D | E )? ) ) ;` のようにカッコを多重にネストさせるよりも、意味のある中間ルール（サブパーツ）へ名前をつけて分割します。
2. **選択肢（Choice）の順序**:
   - 代表的・典型的なパスを先頭（上段）に置き、特殊ケースや例外を後続に並べると、レールロード図の上流本線が綺麗に整流化されます。
3. **繰り返し（Repetition）の明示**:
   - 再帰（`List = Item, List | Item ;`）で書くよりも、`List = Item, { ",", Item } ;` と書くことで、レールロード図上で直感的なループ線（戻り側線）として描画されます。

---

## 7. 大規模文法（数千ルール）のスケーラビリティ

`tanuki_chronicle.ebnf` は、1,000ルール規模の巨大文法に対しても **完全非再帰・反復型アルゴリズム（Queue-driven Topological DP & Iterative DFS）** を採用しており、スタックオーバーフローを起こさずミリ秒単位（>29,000 rules/s パース、>88,000 rules/s 監査）で動作します。

大規模文法を開発・メンテナンスする際は、定期的に `tanuki-ebnf audit <file>` をCIで実行し、エラーゼロ（`0 diagnostics`）を維持してください。
