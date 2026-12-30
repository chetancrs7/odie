# Odie architecture

> Placeholder: each section below will be filled in by the branch that builds it.

## System overview

## LangGraph state machine

The graph takes a match and a selection (for example `1x2_home`) and explains why its odds moved. The code is in `backend/app/agents/`; `run_graph(new_state(...))` runs it.

```text
                 START
                   |
           load_user_context
                   |
              data_hunter
                   |
     +-------------+--------------+
     | too little  | quick        | deep
     v             v              v
 no_signal   quick_verdict      quant
     |             |              |
     |             |         line_analyst
     |             |              |
     |             |       [claim_analyst]     only with a user claim
     |             |              |
     |             |      [portfolio_risk]     only with a bet
     |             |              |
     |             |         risk_manager
     |             |              |
     |             |         synthesizer
     |             |              |
     +-------------+--------------+
                   |
                  END
```

A claim is also checked if there is too little movement: `data_hunter -> claim_analyst -> no_signal`.

### Nodes

| Node | Input | Output | LLM |
| --- | --- | --- | --- |
| `load_user_context` | `user_id` | `user_profile`; `None` for guests, defaults for users without a saved one | No |
| `data_hunter` | `match_id`, `selection` | `match_info`, `odds_history`, `market_context_ticks`, `news_items` | No |
| `quant` | Match, current odds, `team_form` | `quant_baseline` | No (XGBoost) |
| `line_analyst` | Odds, news, quant baseline | `movement_analysis`, `citation_objects`, `precedents`, `related_news` | Deep |
| `claim_analyst` | `user_claim`, odds, `precedents`, news search | `claim_analysis`, see [Claim check](#claim-check-users-claim) | Decision in code, explanation by the deep LLM |
| `portfolio_risk` | `bet_context`, odds, quant baseline, `user_profile` | `portfolio_assessment`, see [Portfolio risk](#portfolio-risk-bet-slip) | No |
| `risk_manager` | Quant baseline, movement analysis, best current price, risk appetite | `risk_assessment` | Decision in code, explanation by the deep LLM |
| `synthesizer` | Everything above | `final_report` | Numbers and citations in code, text by the deep LLM |
| `quick_verdict` | Odds | `final_report` with `quick_mode_note` | Quick |
| `no_signal` | Odds, errors, `claim_analysis` | `final_report` | No |

### Routing

| After | Condition, checked in this order | Next |
| --- | --- | --- |
| `data_hunter` | Movement below 2%, but at least 2 ticks, deep mode and a `user_claim` | `claim_analyst` |
| | Fewer than 2 ticks, or movement below 2% | `no_signal` |
| | `depth_mode` is `quick` | `quick_verdict` |
| | Otherwise | `quant` |
| `line_analyst` | There is a `user_claim` | `claim_analyst` |
| | There is a `bet_context` | `portfolio_risk` |
| | Otherwise | `risk_manager` |
| `claim_analyst` | Movement below 2% | `no_signal` |
| | There is a `bet_context` | `portfolio_risk` |
| | Otherwise | `risk_manager` |

`MOVEMENT_MIN_TICKS` and `MOVEMENT_NO_SIGNAL_THRESHOLD` set the two limits. A failed query also ends in `no_signal`, because it leaves no ticks.

### Quick and deep mode

| | Quick | Deep |
| --- | --- | --- |
| LLM calls | 1, `openai/gpt-oss-20b` | 3, `openai/gpt-oss-120b`; 1 more with a claim |
| Probability | The market's own, from the odds | The quant model |
| News, citations, bull and bear case | No | Yes |
| Verdict | Chosen by the LLM; VALUE needs an expected value above 2% | Chosen by the rules below |

Quick mode compares the market's own probability with its best price, so it will rarely report VALUE.

### How the numbers are computed

- **Movement:** `(max - min) / min` for each bookmaker separately, and the largest one counts. Bookmakers have different margins, so comparing one with another would make a flat line look like a movement.
- **Best price:** the highest of the bookmakers' latest prices. Older prices are no longer on offer. If the user states their own odds, those are used instead, except for a bet with several legs.
- **Selection probability:** from the quant model for 1X2, and from the odds without the bookmaker margin for Over/Under and BTTS, which the model does not cover. If one of the three 1X2 prices is missing, the odds are used there too.
- **Expected value:** `(probability * price - 1) * 100`.

`risk_manager` applies the first rule that matches:

| Condition | Recommendation |
| --- | --- |
| Type is `none`, or movement confidence below 0.4 | `NO_SIGNAL` |
| Type is `trap` with confidence above 0.7 | `TRAP_PASS` |
| Expected value and confidence above the limits for the [risk appetite](#appetite-driven-risk-thresholds); balanced: 2% and 0.6 | `VALUE` |
| Expected value between -2% and that limit (at least +2%), and not a trap | `WAIT` |
| Anything else | `TRAP_PASS` |

The LLM only explains the result: its own verdict, confidence, expected value and citations are overwritten.

A VALUE verdict depends on the quant model's probability, and that model [does not beat the odds on average](#results-on-202425). Treat VALUE as "worth a closer look", not as an edge.

### Appetite-driven risk thresholds

How strict the VALUE rule is depends on the user's profile. The analysis itself is the same for everyone.

| Appetite | Expected value above | Movement confidence above | `WAIT` range |
| --- | --- | --- | --- |
| Conservative | 3% | 0.7 | -2% to 3% |
| Balanced | 2% | 0.6 | -2% to 2% |
| Aggressive | 1% | 0.5 | -2% to 2% |

- `load_user_context` loads the profile and `risk_manager` applies its `risk_appetite`. Guests, users without a profile and invalid values count as balanced. The `RISK_*` settings hold the VALUE limits.
- The rules for `NO_SIGNAL` and for traps are the same for everyone.
- So is the lower end of the `WAIT` range. If it followed the appetite, conservative users would get the milder WAIT for a losing price.
- `RiskAssessment.appetite` records which limits applied, and is saved in `report_json.meta.risk_assessment`.
- Quick mode does not use the profile.

### Claim check (user's claim)

If the request has a `user_claim`, `claim_analyst` decides whether that information is already in the price:

1. `check_user_claim` checks the text again, because the command line runner does not do it. A blocked claim gives `error`, without a search or an LLM call.
2. The MCP tool `search_news` looks for similar news about this match. News about other matches does not count, because the odds of this match say nothing about when the market learned of it. Only news with a similarity of at least `CLAIM_NEWS_MIN_SIMILARITY` counts, and the most similar item sets the time of the news.
3. `compute_timeline` finds the first price that is at least 2% away from the opening price of the same bookmaker. `gap_minutes` is positive if that was after the news, and negative if before.
4. `classify_claim` applies the first rule that matches:

| Condition | Status | Confidence |
| --- | --- | --- |
| No similar news | `no_evidence` | 0.35 |
| The line moved within 24 hours after the news | `already_priced_in` | 0.8 |
| The line moved within 24 hours before the news | `already_priced_in` | 0.75 |
| The line moved, but further from the news | `no_evidence` | 0.4 |
| The largest move is at least 0.5% | `partially_priced_in` | 0.55 |
| No such move, and the news is at most 48 hours old | `not_priced_in` | 0.65 |
| Anything else | `no_evidence` | 0.45 |

The status can also be `error`, `skipped` (no claim, which the routing prevents) or `not_implemented` (only in analyses from before this feature). The `CLAIM_*` settings hold the limits. The logic is in [`claim_check.py`](../backend/app/services/claim_check.py).

The deep LLM only writes `reasoning` and `remaining_uncertainty` (`ClaimExplanation`), and both are filtered. It cannot change the status, the numbers or the evidence. The matched news is added to the citations of the report as `claim_news`, unless the line analyst already cited the same story.

**The check never changes the verdict.** It is information for the user.

**Flat odds:** without a movement there is nothing to explain, so the graph normally stops. That is exactly when a claim may not be in the price yet, so it is still checked. The report is NO SIGNAL with a section about the claim. A bet in the same request is not assessed then.

Limits:

- Only news that is stored for this match is searched. A claim about a story that is only known from another match gets `no_evidence`.
- Similarity compares the wording, not the facts. Short claims without a name often stay below the limit, and a story about the same team can exceed it although it is about something else.
- A move close to the news does not prove that the news caused it.
- News without an embedding is not found.

### Portfolio risk (bet slip)

If the request has a `bet_context`, `portfolio_risk` assesses that bet. All of the math is in [`bet_slip.py`](../backend/app/services/bet_slip.py), without an LLM, so it is fast and gives the same result every time. The writer only puts the numbers into words.

| Result | How it is computed |
| --- | --- |
| `ev_pct`, `ev_best_pct` | Expected value at the user's odds and at the best current price |
| `value_lost_pct` | How far the user's odds are below the best current price; negative if they are better |
| `kelly_fraction_raw` | `(p * b - (1 - p)) / b` with `b = odds - 1`; only with a positive expected value |
| `kelly_fraction` | The raw value times 0.25 (conservative), 0.5 (balanced) or 1 (aggressive) |
| `suggested_stake_pct` | `kelly_fraction`, but at most the profile's `max_exposure_pct` (0.02 without a profile) |
| `suggested_stake_amount` | That share of 200, 1,000 or 5,000 for a small, medium or large bankroll |
| `over_exposure` | The user's stake is above `max_exposure_pct`; needs a bankroll band |
| `correlation_flags`, `mutually_exclusive` | Legs that influence each other, or cannot all win |

`status` is one of:

- `ok`: a single bet. Fields that cannot be computed are `null`, and `notes` says why.
- `multi_partial`: a bet with legs, of which only the correlation was assessed.
- `error`: the assessment failed. The analysis continues without it.
- `skipped`: there was no bet. The routing prevents this.
- `not_implemented`: only in analyses from before this feature.

**Best price:** `current_best_odds` takes the highest of the bookmakers' latest prices, like `best_current_price` in `risk_manager`. The code exists twice because `bet_slip.py` does not import anything from the app. A test checks that they agree.

**Stake and verdict:** the stake follows from the expected value alone, so it can exist although the verdict is `WAIT` or `TRAP_PASS`. The writer only gets to see it with `VALUE`. The saved assessment always has it.

**Several legs:**

- The user's odds are for all legs together, and the probability that all of them win is unknown. So there is no expected value or stake for the whole bet. Correlation is reported, but not turned into a number.
- `risk_manager` judges only the analyzed selection, at the best current price. The combined odds times the probability of one leg would make almost every such bet look like great value.
- If legs exclude each other, `risk_manager` changes the recommendation to `TRAP_PASS`.
- A leg can name another `match_id`. It is then not checked for correlation. Without one, it belongs to the analyzed match.

The directions of the correlation rules come from 3,504 results of five leagues (2023/24 and 2024/25). The ratio compares how often both happen with how often they would if they were independent:

| Pair | Ratio | Pair | Ratio |
| --- | --- | --- | --- |
| Home / away win + over 2.5 | 1.17 / 1.15 | Home / away win + under 2.5 | 0.80 / 0.82 |
| Home / away win + BTTS no | 1.17 / 1.16 | Home / away win + BTTS yes | 0.87 / 0.87 |
| Draw + under 2.5 | 1.55 | Draw + over 2.5 | 0.53 |
| Draw + BTTS yes | 1.38 | Draw + BTTS no | 0.53 |
| Over 2.5 + BTTS yes | 1.44 | Over 2.5 + BTTS no | 0.45 |
| Under 2.5 + BTTS no | 1.65 | Under 2.5 + BTTS yes | 0.48 |

If the odds hardly moved, the graph stops with `NO_SIGNAL` before this node, so the bet is not assessed.

### What confidence means

- In `movement_analysis`, it is how sure the LLM is of the movement type.
- In `risk_assessment` and `final_report`, it is `0.6 * movement confidence + 0.4 * min(1, |expected value| / 5)`, or the LLM's own value in quick mode.

It is never the chance that the bet wins.

### State

| Field | Set by | Content |
| --- | --- | --- |
| `match_id`, `selection`, `depth_mode`, `user_id`, `user_claim`, `bet_context` | Caller | The request |
| `user_profile` | `load_user_context` | Betting preferences |
| `match_info`, `odds_history`, `market_context_ticks`, `news_items` | `data_hunter` | Results of the MCP tools; ticks are oldest first, news newest first |
| `precedents`, `related_news` | `line_analyst` | Similar past movements, and news about other matches; see [RAG pipeline](#rag-pipeline-pgvector) |
| `citation_objects` | `line_analyst` | The items that `movement_analysis` cites |
| `quant_baseline` | `quant` | 1X2 probabilities, `selection_prob`, `favorite`, `is_fallback`, `model_version` |
| `movement_analysis`, `claim_analysis`, `portfolio_assessment`, `risk_assessment`, `final_report` | The node of that step | Dumps of the models in `schemas.py` |
| `trace` | Every node | Node, start time, duration, summary and status |
| `errors` | Any node | One message per failure |

For Over/Under and BTTS, `quant_baseline` holds 0.333 for home, draw and away, which means "not applicable". Only `selection_prob` counts there.

### Errors

A node never raises. It adds a message to `errors`, marks its trace entry as `error` and returns a fallback, so every run ends with a `final_report`:

| Failure | Result |
| --- | --- |
| Match not found, or MCP server or database unreachable | `NO_SIGNAL`, "Upstream error." |
| `quant` cannot load the team form | Neutral form for both teams |
| `line_analyst` cannot search precedents or news | The analysis runs without them |
| `line_analyst` cites something that does not exist | The citation is dropped |
| `line_analyst` gets no answer | Movement type `none`, which leads to `NO_SIGNAL` |
| `risk_manager` gets no answer | The computed recommendation without an explanation |
| `synthesizer` gets no answer | The computed verdict without a narrative |

### How to run

| Command | What it does |
| --- | --- |
| `make run-graph` | Lists 10 matches with their IDs |
| `make run-graph-deep` / `make run-graph-quick` | Analyzes the home win of the first match |
| `make run-graph-json` | The same as deep, as JSON |

`python -m scripts.run_graph --help` shows the other options, such as `--claim`, `--bet-odds` and `--stream`.

## MCP tool server

The graph reads its data through a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server instead of querying Postgres itself. The nodes decide what to do with the data, and the server alone knows how it is stored. Because the protocol is a standard, other MCP clients can use the same tools, and the server could later run elsewhere or be written in another language without changes to the nodes.

```text
[LangGraph node] -> [OdyxMCPClient] -> (JSON-RPC over stdio) -> [FastMCP server process] -> [Postgres]
```

### Tools

| Tool | Purpose | Data source | Used by | Returns |
| --- | --- | --- | --- | --- |
| `get_match_info` | Teams, league, kickoff and status | `matches` | `data_hunter` | Object; fails if the match does not exist |
| `get_odds_history` | Odds of one selection | `odds_ticks` | `data_hunter` | List, oldest first |
| `get_market_context_ticks` | Odds of all selections in a market | `odds_ticks` | `data_hunter` | List, oldest first |
| `get_team_news` | News about a match | `news_items` | `data_hunter` | List, newest first |
| `get_team_form` | Averages over a team's last 5 matches | `team_form` | `quant` | Object with `found` |
| `search_precedents` | Similar past movements | `precedents` (pgvector) | `line_analyst` | List, most similar first |
| `search_news` | Similar news from any match | `news_items` (pgvector) | `line_analyst` | List, most similar first |

The tools in `backend/app/mcp_server/server.py` are plain functions, so tests call them directly. Each call opens its own database session and returns only JSON types.

The two odds tools return the newest `limit` ticks, 50 by default. `data_hunter` asks for 2,000, because movement and opening prices need the whole history.

`load_user_context` still reads `user_profiles` directly, and the quant model runs in the graph's process.

### Client lifecycle

`OdyxMCPClient` starts the server as a subprocess and keeps one session open until it is closed. There are two ways to use it:

- **Shared client:** call `init_mcp_client()` once, let the nodes call `get_mcp_client()`, and call `close_mcp_client()` at the end. `run_graph.py` does this.
- **Context manager:** `async with OdyxMCPClient() as client:` for a client of your own, as in `inspect_mcp.py`.

Open and close the client in the same asyncio task, which the SDK requires.

The client uses the `mcp` SDK directly. `MultiServerMCPClient` from `langchain-mcp-adapters` opens a session for every call by default, which would start a new server process each time and take several seconds. The adapter stays installed for a later phase, in which an LLM may choose the tools.

On stdio, stdout belongs to the protocol. Server code must print to stderr only.

### Errors

A failed call raises an error in the node, which records it in `errors` and is not retried. Without a match or odds, the graph ends in `no_signal`. Without team form or precedents, it goes on. The [error table](#errors) above lists all cases.

`MCP_SERVER_ENABLED=false` and the `--no-mcp` flag of `run_graph.py` skip the server, so every run ends in `NO_SIGNAL`. They are for testing the error path; the nodes have no other way to load data.

### How to run

With Postgres running and seeded:

```bash
make mcp-inspect-list   # the 7 tools
make mcp-inspect-call tool=get_match_info args='{"match_id":"<id>"}'
make run-graph-mcp      # full analysis; same as run-graph-deep
make mcp-run            # only the server, for another MCP client
```

`RUN_MCP_TESTS=1 make backend-test` also runs the test that starts the real server.

## RAG pipeline (pgvector)

Before the line analyst asks the LLM, it looks for similar past movements ("precedents") and for news about other matches in the league. Vector search finds texts with a similar meaning, a keyword search adds texts with a certain word, and a cross-encoder then picks the best. It reads the query and a text together, which is more precise than comparing two vectors but too slow for the whole table.

```text
state -> build_precedent_query -> search_precedents (vector + keyword) -> similarity >= 0.35 -> rerank -> top 5
state -> build_news_query -> search_news (other matches) -> drop known news -> similarity >= 0.35 -> rerank -> top 5
```

The code is in `backend/app/agents/rag/`. The `RAG_*` settings change the limits.

### Queries

`build_precedent_query` describes the match and its movement:

```text
Arsenal vs Chelsea, league EPL, selection 1x2_home, odds down from 1.900 to 1.850 (-2.6%), range 1.85-1.90, n_ticks 2, quant favorite home (p=0.52), news hints: Chelsea striker ruled out, sibling markets: 1x2_draw@3.600, 1x2_away@4.200
```

Parts without data are left out. The prices are those of the bookmaker where the odds moved most, because prices of different bookmakers cannot be compared.

`build_news_query` is a short list of keywords:

```text
Arsenal Chelsea 1x2_home injury lineup team news
```

The keyword for the precedent search is `sharp` if the odds fell by more than 3%, else `injury` if a headline about the match contains that word, else there is none.

### Keyword search

With a keyword, up to half of the search results are the closest precedents that contain it, and vector search fills the rest. They keep their real similarity, so the similarity limit removes them if they do not fit.

This is a simple `ILIKE` search and no replacement for BM25: it knows one keyword, does not weigh how rare a word is, and does not use an index.

### Reranking

The model is `cross-encoder/ms-marco-MiniLM-L-6-v2`: about 80 MB, English only, and roughly 0.3 seconds for 20 texts on a laptop CPU. It is downloaded to `~/.cache/huggingface` on first use. Loading it takes several seconds in every new process. Precedents are ranked by their summary and news by their title, which is short and carries the news.

If the model cannot be loaded, the results keep their order and a warning goes to stderr. `RAG_RERANK_ENABLED=false` turns it off.

Reranking happens in the graph's process and not in the MCP server. The server stays a plain data source that returns the same results to every client, and each client decides how to rank them.

### Citations

The LLM cites items as `kind:index`. `citations.py` looks them up:

| Citation | Section in the prompt | Fields besides `kind` and `index` |
| --- | --- | --- |
| `news:N` | Match News | `source`, `title`, `url`, `published_at` |
| `related_news:N` | Related News | `source`, `title`, `url`, `published_at` |
| `precedent:N` | Precedents | `summary`, `movement_type`, `league`, `similarity` |

Citations with another format, an unknown kind or an index that does not exist are dropped and recorded in `errors`. The rest go to `citation_objects` and from there to `final_report.citations`. The report refers to them as `[1]`, `[2]` and so on, by their position in that list and not by `index`.

If `citation_objects` is empty, the synthesizer looks up the `news:N` citations itself, so states saved by older versions still work.

### Embedding mode

`EMBEDDING_FAST` must match how the database was seeded:

| Seeded with | Setting | Effect |
| --- | --- | --- |
| `make db-seed-fast`, `make db-bootstrap` or `make db-seed-reset` | `EMBEDDING_FAST=true` (default) | Hash embeddings only match identical text, so the searches find almost nothing above the limit |
| `make db-seed` | `EMBEDDING_FAST=false` | Real embeddings; the best precedents score about 0.5 |

On its first precedent search, each server process embeds one stored summary again and compares the two vectors. If they differ (similarity below 0.99), it prints a warning to stderr. The search still runs, but its results are meaningless until the setting is right or the database is seeded again.

### Limitations

- **Precedents follow the wording more than the movement.** On the seed data the search returns nearly only "Sharp move: home odds dropped ..." precedents, even when the odds rose. The prompt therefore calls them weak evidence. See the [results](#results-on-the-seed-data).
- With real embeddings, both processes load a model, which adds much of a minute to a run on a slow machine.
- Both models are made for English.


## AWS simulation (LocalStack + Terraform)

Odie runs its AWS building blocks on [LocalStack](https://www.localstack.io/), a local emulator of the AWS APIs. The project can then show real Terraform, least-privilege IAM and `boto3` code at zero cost and without an AWS account. The Terraform in `infra/terraform/` targets LocalStack through the provider's `endpoints` block, uses LocalStack's dummy `test` credentials and keeps its state locally. A real deployment would use an S3 backend with DynamoDB locking.

| Resource type | Terraform resource | Purpose in Odie | Used in later phases |
| --- | --- | --- | --- |
| S3 bucket | `aws_s3_bucket.models` (`odie-models`) | Model artifacts; versioned, AES256-encrypted, all public access blocked | The ingestion Lambda loads the trained scorer from it |
| DynamoDB table | `aws_dynamodb_table.odds_ticks` (`odie-odds-ticks`) | Raw odds ticks keyed by `match_id` and `tick_key`, with TTL on `expires_at` and the `market_time_idx` GSI | The Lambda writes every fetched tick here |
| IAM role and inline policy | `aws_iam_role.lambda_ingest`, `aws_iam_role_policy.lambda_ingest` | Execution role with write and query access to the table, read access to the bucket's objects, the one SSM parameter and the one log group | Used by the ingestion Lambda |
| SSM parameter | `aws_ssm_parameter.odds_api_key` (`/odie/<env>/odds_api_key`) | SecureString holding the odds API key; Terraform never overwrites a manually set value | The Lambda reads the key at runtime |
| CloudWatch log group | `aws_cloudwatch_log_group.lambda_fetch_odds` (`/aws/lambda/odie-fetch-odds`) | Lambda logs with 14-day retention | Receives the Lambda's logs |
| EventBridge rule | `aws_cloudwatch_event_rule.fetch_odds` (`odie-fetch-odds`) | `rate(15 minutes)` schedule | Invokes the ingestion Lambda |
| Lambda function, permission and event target | `aws_lambda_function.fetch_odds`, `aws_lambda_permission.allow_eventbridge`, `aws_cloudwatch_event_target.fetch_odds` | Fetches odds and stores price changes; see [Ingestion pipeline](#ingestion-pipeline) | Feeds the odds history that the agents analyze |

Terraform also manages three S3 bucket settings (versioning, encryption, public access block) as separate resources.

### What's simulated and what isn't

LocalStack covers S3, DynamoDB, IAM, SSM, EventBridge, Lambda and CloudWatch Logs. LocalStack does not enforce IAM policies by default, so the policy documents least privilege rather than proving it. There is no Bedrock, because Odie uses Groq's free tier for LLM calls, and no VPC, which the free-tier design doesn't need. The free LocalStack image keeps nothing across restarts, so run `make tf-apply` again after one.

### How to run

| Command | What it does |
| --- | --- |
| `make dev-up` | Starts Postgres, LocalStack and Keycloak |
| `make tf-init` | Downloads the providers; run it again when `versions.tf` changes |
| `make tf-fmt` / `make tf-validate` | Formats and validates the configuration |
| `make tf-plan` | Saves a plan to `infra/terraform/tfplan` |
| `make tf-apply` | Applies the saved plan, or plans and applies afresh |
| `make tf-verify` | Runs `backend/scripts/verify_aws_resources.py`: 11 checks, including S3 and DynamoDB round trips; the model check is skipped until a model is uploaded |
| `make tf-destroy` | Removes every resource |

The `terraform` CI job runs fmt, init, validate, apply, verify, the handler tests and destroy against a LocalStack service container.

## Ingestion pipeline

Odds reach Postgres along one of two paths that share the same fetch and transform code.

```text
Local (AWS simulation)

  EventBridge rule --> Lambda (handler.py + ingest_core.py) --> DynamoDB
  every 15 minutes        ^                                        |
                          |                      sync_ticks_to_postgres.py
              The Odds API or synthetic ticks                      |
                                                                   v
                                                                Postgres

Production (free tier; see "Watchlist & notifications" for the job)

  GitHub Actions cron --> ingest_to_postgres --> Neon Postgres
                                 ^
                                 |
                     The Odds API or synthetic ticks
```

| File | Role | Used by |
| --- | --- | --- |
| `backend/app/services/ingest_core.py` | Fetches, transforms and generates odds, and writes them to DynamoDB; standard library and `boto3` only | Lambda and app |
| `backend/lambda/fetch_odds/handler.py` | Lambda entry point | Lambda |
| `infra/terraform/lambda.tf` | Zips both files, deploys the function and connects the schedule | Lambda |
| `backend/app/services/odds_ingest.py` | Writes matches and ticks to Postgres | App and sync script |
| `backend/scripts/sync_ticks_to_postgres.py` | Copies ticks from DynamoDB to Postgres | Local development |
| `backend/scripts/run_ingest_local.py` | Runs the handler without the Lambda runtime | Local development |

### Transform

| The Odds API market | Outcome | Odie market |
| --- | --- | --- |
| `h2h` | home team / `Draw` / away team | `1x2_home` / `1x2_draw` / `1x2_away` |
| `totals`, point 2.5 only | `Over` / `Under` | `ou25_over` / `ou25_under` |
| `btts` | `Yes` / `No` | `btts_yes` / `btts_no` |

`btts` is mapped but not requested. The Odds API offers it only one event at a time, which costs extra credits per match.

A match has the same ID in both stores: `uuid5(NAMESPACE_URL, "odds_api:<event id>")`.

### Idempotency

- **DynamoDB:** a tick is written only if its price differs from the latest one for that match, market and bookmaker. The writer reads a match's history newest first, 20 items at a time, until it finds that price. The first tick is marked `is_opening`; ticks within 5 minutes of kickoff, or after it, are marked `is_closing`.
- **Postgres:** `ingest_to_postgres` applies the same rule. In addition, a unique constraint on match, market, bookmaker and timestamp with `ON CONFLICT DO NOTHING` makes repeated syncs harmless. Matches are upserted by `external_id`.

### Synthetic fallback

Without a usable API key, or when the API fails, ingestion generates synthetic matches and prices. This keeps CI free, allows offline development and protects the API quota. Match IDs and prices depend only on the date, so repeated runs on one day write nothing new. The summary shows `"mode": "synthetic"`, and `errors` holds the reason if a live call failed. Set `ODDS_USE_SYNTHETIC_FALLBACK=false` to report the error without generating data.

A live run costs one credit per league, region and market: 10 with the defaults, out of 500 a month on the free plan. The EventBridge target therefore always sends `{"force_synthetic": true}`. Invoke the Lambda without it for live odds.

### How to run

| Command | What it does |
| --- | --- |
| `make ingest-all` | Applies Terraform, invokes the Lambda and syncs to Postgres |
| `make lambda-invoke` | Invokes the Lambda in LocalStack with synthetic data |
| `make sync-ticks` | Copies ticks from DynamoDB to Postgres |
| `make ingest-local` | Runs the handler without the Lambda runtime |

## Quant baseline

The quant model gives baseline home, draw and away probabilities for a match, from team form and bookmaker odds. It is an XGBoost classifier trained offline on free data from [football-data.co.uk](https://www.football-data.co.uk/). The LangGraph `quant` node uses its output as a fixed numeric anchor, and the LLM agents reason on top of it instead of inventing probabilities.

| File | Role |
| --- | --- |
| `backend/app/services/quant_features.py` | Feature engineering for training and inference; pure pandas and numpy |
| `backend/app/services/quant_model.py` | `QuantModel`: load, predict, fall back, upload and download |
| `backend/scripts/download_football_data.py` | Downloads five leagues for 2023/24 and 2024/25 |
| `backend/scripts/train_quant.py` | Trains, calibrates, evaluates and saves; fills `team_form` |
| `backend/scripts/eval_quant.py` | Evaluates a saved model on one season |

### Features

The order below is part of the model contract.

| Feature | Source | Used in training | Used in inference |
| --- | --- | --- | --- |
| `home_form_5` | Average points over the last 5 matches | Earlier rows of the CSV | Form dict |
| `away_form_5` | Same, away team | Earlier rows of the CSV | Form dict |
| `home_form_5_goals_for` | Average goals scored over the last 5 | Earlier rows of the CSV | Form dict |
| `home_form_5_goals_against` | Average goals conceded over the last 5 | Earlier rows of the CSV | Form dict |
| `away_form_5_goals_for` | Same, away team | Earlier rows of the CSV | Form dict |
| `away_form_5_goals_against` | Same, away team | Earlier rows of the CSV | Form dict |
| `home_rest_days` | Days since the previous match, at most 14; 7 if there is none | CSV dates | Form dict |
| `away_rest_days` | Same, away team | CSV dates | Form dict |
| `implied_home` | `1 / odds`, scaled so that the three sum to 1 | `Avg*`, else `PS*`, else `B365*` | `odds_implied` |
| `implied_draw` | Same, draw | Same columns | `odds_implied` |
| `implied_away` | Same, away win | Same columns | `odds_implied` |
| `implied_overround` | Sum of the raw `1 / odds`, minus 1 | Same columns | `odds_implied` |
| `home_is_favorite` | 1 if `implied_home` is above `implied_away` | Derived | Derived |
| `league_code` | EPL 0, La Liga 1, Serie A 2, Bundesliga 3, Ligue 1 4 | File name | Input |

Each match sees only the matches before it, and form restarts every season. A team without earlier matches gets neutral form: 1.5 points, 1.4 scored and 1.3 conceded. A match without odds gets 1/3 for each outcome.

Pass `odds_implied` as raw `1 / odds` values. If they are already normalized, the bookmaker margin is unknown and recorded as 0. The training odds always had a margin of 3.5% to 6%, so the prediction shifts noticeably.

### Training pipeline

```text
football-data.co.uk CSVs          download_football_data.py
          |
          v
 feature engineering              quant_features.py
          |
          v
 XGBoost, multi:softprob          first 80% of 2023/24
          |
          v
 early stopping, calibration      last 20% of 2023/24
          |
          v
 metrics                          all of 2024/25, used for nothing else
          |
          v
 quant_v1.json + quant_v1.meta.json --> S3 (odie-models), with --upload
          |
          v
 team_form in Postgres            skipped with a warning if unreachable
```

If the validation season has no results, a random 20% of the training season replaces it.

### Results on 2024/25

| | Log-loss | Brier | Accuracy |
| --- | --- | --- | --- |
| Model, calibrated | 0.9810 | 0.5841 | 0.5377 |
| Model, raw | 0.9864 | 0.5871 | 0.5280 |
| Bookmaker odds alone | 0.9640 | 0.5731 | 0.5360 |

Lower is better for log-loss and Brier (0 to 2). **The model does not beat the odds it takes as input**, which is normal for closely priced leagues and one season of training data. Treat it as a sanity check: a gap between model and market is not evidence of value on its own. It also almost never picks a draw as the favorite.

### Calibration

Calibration uses Platt scaling (scikit-learn's `CalibratedClassifierCV` with `method="sigmoid"`), one curve per class, after which the three values are scaled to sum to 1. Isotonic regression was worse than no calibration here (log-loss 1.008), because 350 matches are too few for it. The fitted parameters are saved as plain numbers in the metadata.

### Model contract

- `quant_v1.json` is XGBoost's own JSON format, cut to the best round. Its output already is probabilities, so no softmax is applied.
- `quant_v1.meta.json` holds `version`, `trained_at_iso`, `data_hash`, `hyperparams`, `feature_names`, `feature_order`, `class_labels`, `calibration` and `metrics`. The top-level metrics describe the calibrated output; `raw` and `bookmaker` are listed next to them.
- Nothing is pickled. The model is rejected if its features or classes differ from what the code expects.
- The class order is always `["H", "D", "A"]`, as 0, 1 and 2.
- `predict()` returns a `QuantResult`: three probabilities rounded to 4 decimals, the favorite and its probability, `is_fallback`, `model_version` and the 14 features.

### Fallback

`QuantModel` loads the local files, or the S3 copy if there is no local model. `predict()` never raises. If loading or predicting fails, it returns the normalized odds with `is_fallback=True`, or 45% / 27% / 28% if there are no usable odds. A failed load is not repeated on every call, so call `load()` or restart the process to try again.

### Team form

Training writes one row per team to `team_form`, with its form after its latest match in the CSVs. Two limits matter to the `quant` node:

- Names are spelled as on football-data.co.uk (`Man United`), while The Odds API uses other spellings (`Manchester United`), so a mapping is needed. Until then, teams without a match use neutral form.
- `rest_days` is the gap between the team's two latest matches, not the rest before its next one.

### How to run

| Command | What it does |
| --- | --- |
| `make quant-bootstrap` | Downloads the data, trains, uploads the model and fills `team_form` |
| `make eval-quant` | Evaluates the saved model on 2024/25 |
| `make download-data` | Downloads the CSVs that are missing |
| `make train-quant` | Trains and uploads; `make upload-model` is the same for now |

## Request + SSE flow

The API is in `backend/app/api/v1`. Only [`analysis_runner.py`](../backend/app/services/analysis_runner.py) runs the graph.

```mermaid
flowchart LR
    A[Token<br/>401] --> B[Body<br/>422] --> C[Match exists<br/>404] --> D[Guardrail<br/>400] --> E[Rate limit<br/>429] --> F[Wait for the lock]
    F --> G[Start MCP] --> H[Run the graph] --> I[Stop MCP] --> J[Filter the texts] --> K[Save] --> L[JSON or SSE]
```

The rate limit is checked last, so a request that cannot run does not use up the quota.

A `bet_context` or a `user_claim` with `depth_mode: "quick"` is rejected with a 422, because quick mode would ignore them.

A `user_estimate` also needs deep mode. The runner saves it in `user_estimates` and as `meta.user_estimate` in the report. It is not part of the graph's state, so it cannot affect the verdict. The result is filled in [later](#feedback-gut-check--calibration).

The guardrail step runs `check_user_claim` in `analyze.py`. It blocks the claim or cleans it up before the graph runs, and `claim_analyst` checks it again.

### Endpoints

All paths start with `/api/v1`. "Any" means a guest or a signed-in user.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/healthz`, `/readyz` | open | Liveness, and whether the database answers |
| POST | `/guest-token` | open, limited per IP | New guest token |
| GET | `/me` | any | Who the caller is |
| GET | `/me/profile` | signed-in | Profile, or the defaults if none was saved |
| PUT | `/me/profile` | signed-in | Replace the profile |
| DELETE | `/me/profile` | signed-in | Delete the profile; can be repeated |
| GET | `/matches` | any | Matches with an odds summary; filters `league`, `status`, `from`, `to` |
| GET | `/matches/{id}` | any | One match with each bookmaker's latest prices |
| GET | `/matches/{id}/odds` | any | Odds history of a `market`, a `market_group`, or all markets |
| GET | `/board` | any | The next matches with their latest analysis |
| POST | `/analyze` | any | Run an analysis, answer with JSON |
| POST | `/analyze/stream` | any | Run an analysis, answer with events |
| GET | `/analyses` | any | The caller's analyses |
| GET | `/analyses/{id}` | owner, or any with `share_token` | One analysis |
| GET | `/analyses/share/{token}` | open | One analysis by its share link |
| POST | `/analyses/{id}/share` | signed-in owner | Replace the share link |
| DELETE | `/analyses/{id}` | signed-in owner | Delete an analysis |
| POST | `/analyses/{id}/feedback` | signed-in, own or public analysis | Save feedback |
| GET | `/analyses/{id}/feedback` | signed-in, own or public analysis | The caller's feedback, or null |
| DELETE | `/analyses/{id}/feedback` | signed-in, own or public analysis | Delete the caller's feedback; can be repeated |
| GET | `/me/calibration` | signed-in | Estimates compared with results, and feedback counts |
| GET | `/me/reliability` | signed-in | Verdicts rated as right, `group_by` league or market |
| GET | `/watchlist` | signed-in | Watched markets with current odds and the latest verdict |
| POST | `/watchlist` | signed-in | Watch a market; 409 if already watched |
| PATCH | `/watchlist/{id}` | signed-in | Change the threshold or the verdict alerts |
| DELETE | `/watchlist/{id}` | signed-in | Stop watching; can be repeated |
| GET | `/notifications` | signed-in | Notifications, filter `read` |
| POST | `/notifications/{id}/read` | signed-in | Mark one as read |
| POST | `/notifications/read-all` | signed-in | Mark all as read |
| DELETE | `/notifications/{id}` | signed-in | Delete one; can be repeated |
| POST | `/internal/ingest` | `X-Internal-Token` | Fetch and store current odds |
| POST | `/internal/refresh-board` | `X-Internal-Token` | Refresh the board and send alerts |
| POST | `/internal/settle-estimates` | `X-Internal-Token` | Save the results for users' estimates |

An odds history of several markets has one summary per market in `summaries`. Its `summary` then holds only the number of ticks, because prices of different markets do not compare.

The board is visible to everyone, so it only shows analyses of `BOARD_REFRESH_DEFAULT_MARKET` by the board refresh (`user_id = 'system'`) and the sample data (no `user_id`), never one that a user asked for.

### Events

| Event | Data |
| --- | --- |
| `started` | `analysis_id`, `match_id`, `selection`, `depth_mode` |
| `node_started` | `node`, `label` |
| `node_completed` | `node`, `duration_ms`, `status`, `summary` |
| `token` | `text`, a few words of the narrative |
| `final` | `analysis_id`, `share_token`, `verdict`, `confidence`, `ev_pct`, `report`, `trace`, `errors` |
| `error` | `message`, `retryable` |

- Every stream ends with `final` or `error`. After `SSE_HEARTBEAT_SECONDS` of silence a comment line keeps the connection open.
- **`token` is not live LLM output.** All prompts ask for structured answers, which Groq cannot stream. The runner sends the finished narrative in pieces, after it was filtered and saved.
- The stream is a `POST`, because the request has a body and an `Authorization` header. The browser's `EventSource` supports neither, so the frontend needs a client based on `fetch`, such as `fetch-event-source`.
- If the client leaves, the analysis is cancelled and not saved, but it still counts toward the rate limit.

### Design decisions

- **One analysis at a time.** `ANALYSIS_LOCK` makes the others wait, because the nodes share one MCP client and Groq's rate limit is low. While waiting, a stream sends heartbeats. More throughput needs a queue with workers. The lock only covers one process, so run a single one.
- **One MCP server per run.** It starts and stops in the same task, as the SDK requires. That adds a few seconds to each run. If it does not start, the run ends in `NO_SIGNAL` and the reason is in `errors`.
- **The final state** is the output of the `on_chain_end` event without parents, which is the graph's own.
- **No `Depends(get_db)` on the analysis routes.** FastAPI would keep that database connection open for the whole stream.
- **The generator does not await the cancelled task.** Starlette cancels a response repeatedly when the client leaves. An `await` would pass that on and interrupt the MCP shutdown, and the lock would never be released.
- **Pure ASGI middleware**, because Starlette's `BaseHTTPMiddleware` gets in the way of streaming.

### What is saved

`analyses.report_json` has the fields of `FinalReport` at the top level, and `meta` with `trace`, `errors`, `movement`, `quant_baseline`, `risk_assessment`, `portfolio_assessment`, `claim_analysis`, `citation_objects`, `depth_mode`, `guardrail_flags`, `latency_ms`, `usage`, `user_estimate` and `is_placeholder`. `_persist_analysis` also saves the user's bet, claim and estimate in `bet_contexts`, `user_claims` and `user_estimates`. `meta.portfolio_assessment` is the full [assessment of the bet](#portfolio-risk-bet-slip), or `null` without one. It is not part of the `report` that `/analyze` returns, so read the saved analysis to get it.

`user_claims` holds the result of the claim check: `verdict_text` is the status, and `evidence` is the list of matched news and similar past movements. `priced_in` is true for `already_priced_in` and `partially_priced_in`, false for `not_priced_in`, and NULL otherwise. The whole analysis is in `meta.claim_analysis`.

A share link shows `report_json` with the claim and the estimate, but without the owner's stake and bankroll. `share_view.py` keeps the prices and correlations of the bet's assessment, and removes sentences about the stake from the texts. The stored report and the owner's view stay complete.

## Watchlist & notifications

A user watches a market of a match with a threshold and, optionally, alerts for changed verdicts. A scheduled job refreshes the board and creates the notifications.

```
GitHub Actions cron (refresh-board.yml) --> scripts/refresh_board.py
  |
  |-- POST /internal/ingest           new odds
  `-- POST /internal/refresh-board --> board_refresh.refresh_board
         |
         for each match in the window, watched ones first
           for each market in {board market} + watched markets
             skip if the last system analysis is recent
             run_analysis(user "system", deep)
             _send_alerts --> notifications
```

[`watchlist_service.py`](../backend/app/services/watchlist_service.py) holds the queries behind the endpoints, [`board_refresh.py`](../backend/app/services/board_refresh.py) the job and the alerts.

### Alert rules

They are checked for every watched market right after its analysis, in this order. The first one that matches sends the alert.

| Rule | Condition |
| --- | --- |
| Cooldown | The item had an alert within `WATCHLIST_NOTIFY_COOLDOWN_MINUTES`: nothing is sent |
| `verdict_change` | `alert_on_verdict` is on, and the verdict differs from the previous system analysis |
| `watchlist_move` | The price moved by at least `threshold_pct` since the opening, and also since the last movement alert |

- **Movement** is the change from the first opening price to the best current one, which is the highest of the bookmakers' latest prices. `GET /watchlist` shows the same numbers.
- **The price of the last alert** comes from the saved notification. If the user deleted it, it is calculated from the odds at `last_notified_at`.
- **No new columns.** Everything else comes from `analyses` and `odds_ticks`.

### Payloads

Both types have `watchlist_id`, `match_id`, `match_label`, `league`, `market`, `analysis_id` and `share_token`.

| Type | Also |
| --- | --- |
| `verdict_change` | `prev_verdict`, `new_verdict`, `confidence`, `ev_pct` |
| `watchlist_move` | `movement_pct` (percent), `threshold_pct` (fraction), `opening_price`, `current_price` |

### Design decisions

- **One MCP server per analysis**, as for users. A server shared by the whole refresh would be stopped by the first user analysis that runs in between, because both use the same client.
- **`ANALYSIS_LOCK` is only held per analysis**, so users wait for one analysis and not for the whole refresh.
- **One failure does not stop the job.** It is listed in `errors`, without messages that could contain SQL, because the summary ends up in the public log of the workflow.
- **System analyses** use the balanced appetite. They do not appear in anyone's `GET /analyses`.

### Limits

- **An outage can change a verdict.** If Groq or the MCP server fails, the run is saved with a fallback verdict, which can send a `verdict_change` alert, and another one when it works again. The summary lists such runs in `errors`.
- **A bookmaker's move can be hidden.** The two prices can come from different bookmakers. If one drops by 5% and another still offers more, the measured movement is smaller. In the sample data, 21 of 150 markets moved by 5% by this rule, and 46 if each bookmaker is compared with its own opening price.
- **Only matches in the window** are checked, at most `BOARD_REFRESH_MAX_MATCHES`. If more are watched, the later ones are left out.
- **Costs grow with the watched markets:** 3 LLM calls each, on top of the board's own.
- **The request stays open** until the refresh is done, which can take minutes. A proxy in front of the API must allow that.
- In-app only, no email or push.

## Feedback, gut-check & calibration

Signed-in users can rate an analysis (`useful`, `verdict_right`, `note`) and send their own probability with a deep analysis (`user_estimate`). Two endpoints evaluate this per user: calibration scores the estimates against the results, and reliability shows how often the user rated Odie's verdict as right. The endpoints are listed under [Request + SSE flow](#endpoints).

```
POST /analyze {user_estimate: 0.65}
  `-- analysis_runner --> user_estimates (actual_outcome NULL)
                             ^
POST /internal/settle-estimates sets actual_outcome
                             |
GET /me/calibration <--------+-- buckets + Brier score

POST /analyses/{id}/feedback --> feedback --> GET /me/calibration (counts)
                                          `-> GET /me/reliability (accuracy)
```

[`feedback_service.py`](../backend/app/services/feedback_service.py) saves and counts feedback, [`calibration_service.py`](../backend/app/services/calibration_service.py) holds the math and the settlement.

### Feedback rules

- **Access:** the user's own analyses and the public ones, which are those of the board refresh (`user_id = 'system'`) and sample data (no `user_id`). Any other analysis is a 404, the same as one that does not exist.
- **One row per analysis and user.** Migration `0004` adds a partial unique index on `(analysis_id, user_id) WHERE user_id IS NOT NULL`, and the same for `user_estimates`. Saving is a single `INSERT ... ON CONFLICT DO UPDATE`, so two requests at once cannot create two rows.
- **Saving replaces everything** except the ID and `created_at`. Fields that are left out become null.

### Calibration math

An outcome is the result of the market, and `SELECTION_WIN_MAP` says whether the selection won:

| Market | Outcomes | Wins |
| --- | --- | --- |
| `1x2_home`, `1x2_draw`, `1x2_away` | `home`, `draw`, `away` | The one in the name |
| `ou25_over`, `ou25_under` | `over`, `under` | The one in the name |
| `btts_yes`, `btts_no` | `yes`, `no` | The one in the name |

- **Counts:** `pending` has no outcome yet, `unmapped` has one that does not fit the market, such as `home` for `ou25_over`. The rest is `settled`, and only those are scored.
- **Buckets:** 10, from `0.0-0.1` to `0.9-1.0`. The index is `min(9, max(0, int(estimate * 10)))`, so 0.7 belongs to `0.7-0.8`. Each has `count`, `mean_estimate`, `actual_win_rate` and `gap`, which is the win rate minus the mean estimate. A negative gap means that the user was too confident.
- **Brier score:** the mean of `(estimate - won)²`, with `won` as 1 or 0. 0 is perfect, and always saying 50% gives 0.25.
- All numbers are rounded to 4 decimals.

### Reliability

Accuracy is the share of `verdict_right = true` among the user's answers to that question, grouped by the match's league or the analysis's market. Feedback without that answer is left out. It is the user's opinion and is not compared with results.

### Settlement

`POST /internal/settle-estimates` takes up to 200 pairs of `analysis_id` and `actual_outcome`. It only fills in estimates without an outcome, so a job can repeat it safely. `updated` counts the estimates that changed, and unknown analyses are ignored.

### Limits

- **Results are not fetched automatically.** A future job has to call the settlement endpoint.
- **A wrong result stays.** The endpoint does not check whether the outcome fits the market and never overwrites one. Correct mistakes in the database.
- **Deleting an analysis** also deletes its feedback and estimate, so both disappear from the statistics.
- **Per user only.** There is no calibration across users or of Odie itself. With few settled estimates, the win rate of a bucket says little.
- **Guests** can send an estimate, which is saved under their temporary ID, but they cannot see a calibration or give feedback.

## Security (OIDC + guardrails)

[The runbook](runbook.md) has the procedures: changing secrets, handling incidents, deleting personal data and tuning the guardrails.

### Who is calling

| Token | Checked with | Subject |
| --- | --- | --- |
| OIDC access token (RS256) | The provider's public keys | The `sub` claim |
| Guest token (HS256) | `GUEST_TOKEN_SECRET` | `guest:<uuid>` |
| None | `DEV_AUTH_BYPASS_USER`, only with `APP_ENV=local` | That user |

- **OIDC.** The keys come from the provider's discovery document and are cached for an hour. An unknown key ID triggers a refresh, at most every 10 seconds. The token must be meant for this app: `OIDC_AUDIENCE` or `OIDC_CLIENT_ID` in `aud`, or the client ID in `azp`, where Keycloak puts it.
- **Providers.** Keycloak runs locally (`http://localhost:8080/realms/odie`, client `odie-web`). A hosted one such as Auth0 or Zitadel only needs other `OIDC_*` values. The API only checks tokens; the frontend does the sign-in.
- **Guests** can try the app without an account. Their tokens last 2 hours, and they cannot delete or re-share analyses.

### Personal data and profile

- **Stored** in `user_profiles`: the user's ID, risk appetite, optional bankroll band, maximum exposure, bookmakers, leagues and default depth. No account data and no exact bankroll.
- **Watching a market** saves a profile with the defaults if there is none, because `watchlist` refers to it.
- **Deleting** the profile also deletes the watchlist and the notifications through their foreign keys. Analyses stay, because `analyses.user_id` has no foreign key. Users delete those one by one, which also deletes the feedback and the estimate that belong to them.
- **Feedback** is only shown to the user who wrote it. A `user_estimate` is saved with the analysis, so anyone with the share link can see it. It is not sent to the LLM.
- **Guests** have no profile and get a 403.
- **Who sees it:** only the user reads the profile. Two parts of it are saved with an analysis, may be mentioned in its text and are sent to the LLM: the risk appetite, and with a bet also the bankroll band and the stake as a share of the bankroll. Anyone with the share link can see them.

### Rate limits

| Who | Quick, per hour | Deep, per hour | Counted per |
| --- | --- | --- | --- |
| Guest | 3 | 1 | token and IP address |
| Signed-in user | 30 | 20 | user |
| New guest tokens | 10 | | IP address |

Guests are also counted per IP address, because a new token would otherwise reset the limit. People behind one shared address share it.

- The counts are in memory: a restart clears them, and processes do not share them. More containers need a shared store such as Upstash Redis behind `SlidingWindowLimiter`.
- The IP address comes from `X-Forwarded-For`. Each proxy adds the address it was called from at the end, and everything before that can be made up by the caller. `TRUSTED_PROXY_COUNT` says how many proxies are in front of the API, and the entry that many places from the end counts. With 0, the default, or if the header is missing or too short, it is the address of the connection.
- The limits slow abuse down but do not stop someone with many IP addresses.

### Guardrails

- **Claims** are checked against patterns for prompt injection (`prompt_injection`) and for requests for a certain outcome (`certainty_request`). A match is answered with 400. The patterns are deliberately simple and also block harmless sentences, for example any with "act as".
- **Claims are untrusted input.** They pass the input check before the graph and again in `claim_analyst`, and the LLM's explanation goes through `filter_output_text`.
- **Reports** have phrases such as "guaranteed win" replaced with "(no outcome is certain)", and the matches are saved in `guardrail_flags`. This includes harmless uses such as "not a sure bet".

#### LLM classifier

`check_user_claim_async` is what `/analyze`, `/analyze/stream` and `claim_analyst` call. It checks the patterns first and stops if one matches. With `GUARDRAILS_LLM_CLASSIFIER_ENABLED=true` (off by default), the quick model then judges the claim (`GuardrailVerdict`) and can block it as `prompt_injection`, `certainty_request`, `manipulation`, `off_topic` or `other`.

- **An error lets the claim through** with the result of the patterns, also after 10 seconds without an answer. A problem at Groq must not lock users out. Each case is logged as `classifier_error`.
- **Cost:** one small call per check, so two per analysis with a claim. The call in the API happens before the trace starts and is not in the saved cost.
- **Order:** the check in the API runs before the rate limit, like the patterns. With the classifier, blocked requests therefore cost tokens without using up the quota.

### Secrets, CORS and errors

- Secrets are in `.env` locally and in Google Secret Manager in production, see [the deployment guide](deploy.md). With `APP_ENV=production` the API [checks its settings](#unsafe-settings-in-production) before it starts.
- CORS allows `FRONTEND_ORIGINS` and Vercel's preview addresses. That pattern matches every site on `vercel.app`, which is acceptable because the API uses no cookies (`allow_credentials=False`).
- Errors look like this, except inside a stream. Details of internal errors are only logged, under the `X-Request-ID` of the response.

```json
{"error": {"code": "rate_limited", "message": "...", "details": {"retry_after_seconds": 3569}}}
```

### Response headers

`SecurityHeadersMiddleware` adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` and `Permissions-Policy` to every response, `Cache-Control: no-store` to `/api/v1/*` except streams, and `Strict-Transport-Security` in production. Headers that a route sets itself are kept. It is pure ASGI, so it does not hold back streams. It sits between the CORS middleware, which is outermost, and `RequestContextMiddleware`, which answers unexpected errors, so error responses have the headers too.

There is no Content-Security-Policy, because the Swagger UI on `/docs` needs inline scripts.

### Unsafe settings in production

With `APP_ENV=production`, `create_app()` raises a `RuntimeError` that lists every problem that [`validate_production_settings`](../backend/app/core/prod_checks.py) finds:

- `GUEST_TOKEN_SECRET` is the default or shorter than 32 characters, or `INTERNAL_API_TOKEN` is the default or shorter than 16
- `DEV_AUTH_BYPASS_USER` is set
- CORS allows any site. The pattern is tried with foreign addresses, so `https://.+` is found as well as `.*`
- `DATABASE_URL` is not a PostgreSQL address
- Guest tokens last more than 24 hours, or one IP address may get more than 100 per hour
- `GUARDRAILS_ENABLED` is false

A missing Groq key, the local database address, Langfuse or the classifier being off, and an empty `OIDC_AUDIENCE` are only logged.

### Automatic checks

| Test in `tests/core/` | Proves |
| --- | --- |
| `test_route_auth_inventory.py` | Every route needs a user or guest token or the internal token, or is on a short list of public ones. It also compares the routes with the OpenAPI document, so that none is missed |
| `test_iam_least_privilege.py` | The Terraform files have no wildcard actions, resources or principals, the bucket is private, and the API key is encrypted |
| `test_secret_hygiene.py` | `app/` and `scripts/` contain nothing that looks like a secret, and no `.env` file is committed |

CI runs all of them. Its `security` job also runs gitleaks on the commits, and pip-audit, which only informs.

### Human approval

Odie takes no action that would need approval: it places no bets and moves no money. [The runbook](runbook.md#5-human-approval-for-risky-actions) lists what a feature that does so must have, first of all a confirmation by the user for every action.

## Observability (Langfuse)

The code is in `app/agents/observability/`. Langfuse is optional and never in the way: every call to it is wrapped, so that an error is logged and the analysis goes on.

```text
odie.analysis                 trace ID = analysis ID without dashes
└─ LangGraph
   ├─ data_hunter             one span per node
   │  ├─ mcp.get_match_info   one span per tool call
   │  └─ mcp.get_odds_history
   ├─ line_analyst
   │  ├─ mcp.search_precedents
   │  └─ ChatGroq             one generation per LLM call: prompt, answer, model, tokens
   └─ …
```

| Part | Does |
| --- | --- |
| `langfuse_client.py` | Holds the shared client. `None` if `LANGFUSE_ENABLED` is false, a key or the host is empty, or the setup failed. The API creates it at startup and sends the last traces at shutdown |
| `tracing.py` | `analysis_trace` opens the root span and `mcp_span` a tool call's. `create_callback_handler` returns Langfuse's LangChain callback, which adds nodes and LLM calls below the active span. `score_analysis` adds a score |
| `usage.py` | `UsageCollector`, a second callback that adds up tokens and cost. Works without Langfuse |
| `cost.py` | Prices per million tokens |

`run_analysis` opens the trace and passes both callbacks to the graph. `scripts/run_graph.py` does the same with a random trace ID, because it saves nothing; `--no-langfuse` turns tracing off for one run. The Langfuse SDK is built on OpenTelemetry, so spans follow the running asyncio task. The callback has to run in that task (`run_inline`), or tool calls would not be placed below their node.

### What is sent

- The root span has the match, selection, depth, league and appetite, whether there was a bet, a claim or a user ID and whether the user is a guest, then the verdict, confidence, EV and usage.
- Nodes and LLM calls are recorded with their input and output. **That includes the text of the user's claim and the bet.** Fields named `user_id` are replaced by `[redacted]` before anything is sent.
- Tool calls have their arguments, but of the result only the size.
- Feedback becomes the scores `useful` and `verdict_right` (1 or 0). The score's ID is a hash of analysis, user and name, so changed feedback replaces the old score. Feedback on analyses that were not traced leaves a score without a trace.

### Tokens and cost

The estimate is input and output tokens times the list price of the model. Prices are copied by hand from Groq's site and unknown models get a high default, so the numbers are not a bill. `analyses.token_cost` has 4 decimals and is `NULL` without LLM calls; `report_json.meta.usage` has 6 decimals and the tokens. Calls that fail report no tokens and are not counted.

### Logs

Every line contains the request ID and the analysis ID, or `-`. They are context variables (`app/core/context.py`), which each request has for itself. The logger `odie.analysis` writes one line per analysis with verdict, latency, tokens, cost and trace ID (`disabled` without Langfuse).

### Settings and limits

| Setting | Default | |
| --- | --- | --- |
| `LANGFUSE_ENABLED` | `true` | Keys and host must be set as well |
| `LANGFUSE_SAMPLING_RATE` | `1.0` | Share of the analyses that are traced |
| `LANGFUSE_DEBUG` | `false` | Detailed logs of the SDK |
| `LANGFUSE_TIMEOUT_SECONDS` | `5` | Per request, in the background |

- If the server does not answer, the SDK logs a line or two per analysis and the traces are lost. Analyses are not slower.
- With a sampling rate below 1, the log line has a trace ID for analyses that were not traced too.
- Langfuse may show no cost, because it does not know the prices of the gpt-oss models. The estimate is in the metadata of the root span.
- Other entry points, such as the evals, are not traced.
- The local server runs without Langfuse's AI gateway and without uploads of media, neither of which Odie uses.

## Evaluation (full pipeline)

### RAG evaluation

This part covers the search for precedents and news, and what the line analyst makes of the results. `scripts/eval_rag.py` runs it.

#### Dataset

`backend/evals/rag_dataset.json` holds 8 matches with the results that a good search would return. `make build-rag-dataset` creates it with rules that never use the search:

- **Precedents:** all precedents of the type that fits the movement. The type is `news` if there was news about the match within 24 hours before kickoff, else `sharp` if the odds fell and `public` if they rose.
- **News:** all news about other matches in the league that names one of the two teams.

These labels are rough: falling odds are not always sharp money. The dataset contains database IDs. The seed creates the same IDs in every fresh or reset database, so the file only has to be built again when the data changes.

#### Two modes

| | `make eval-rag` | `make eval-rag-llm` |
| --- | --- | --- |
| Runs | Data loading and retrieval, as in the graph | The same, then the line analyst |
| LLM calls | None | About 8 per match |
| Measures | hit@k and precision | Also faithfulness and answer relevancy |
| Fails if | No match has a correct precedent, or a search fails | Also if the mean faithfulness is below `RAG_FAITHFULNESS_THRESHOLD` (0.7) |

- **hit@k:** the share of matches with at least one correct result.
- **precision:** the share of correct results. The table shows next to it what random picks would reach, because one hit is easy to get by chance.
- **Faithfulness:** whether the reasoning contradicts the context. The context is everything the reasoning can be based on: retrieved items, the match's own news, the odds and the model's probabilities.
- **Answer relevancy:** whether the reasoning is about the question.

With fast embeddings the search finds nothing, so `make eval-rag` fails and says why.

#### Results on the seed data

With real embeddings and reranking:

| | hit@5 | Precision | Random picks |
| --- | --- | --- | --- |
| Related news | 1.00 | 0.70 | 0.15 |
| Precedents | 0.12 | 0.12 | 0.17 |

Without reranking, the precision is 0.55 for news and stays the same for precedents.

The news search works. The precedent search is no better than chance at finding the right type: the query shares most words with one template of the seed data, which describes falling home odds. More varied precedents, or a filter by direction, should help.

#### The judge

`GroqJudge` in `rag/eval_judge.py` passes DeepEval's prompts to the model in `GROQ_MODEL_JUDGE`, with temperature 0. Small models can give unreliable faithfulness scores. If the scores vary a lot between runs, use a larger model there. DeepEval's telemetry is turned off.

#### In CI

CI runs the pipeline on the dataset with a mock MCP client and a fake LLM, and checks that every citation points to a retrieved item. Real grading only runs with `RUN_RAG_EVAL=1` and a Groq key:

```bash
RUN_RAG_EVAL=1 make backend-test
```

### Full-pipeline evaluation

This part covers what every node and personalization feature decides, so that a change in the rules is noticed in CI. A second, optional pass grades the LLMs' texts and tracks latency and cost.

| File (in `backend/`) | Purpose |
| --- | --- |
| `app/agents/evals/dataset.py` | Format, loading and validation of the scenarios |
| `app/agents/evals/deterministic.py` | Runs scenarios against the rules, without I/O |
| `app/agents/evals/metrics.py` | DeepEval metrics for Odie's own texts |
| `scripts/build_full_eval_dataset.py` | The scenarios. Writes the dataset |
| `scripts/run_evals.py` | Report, baseline and the LLM pass |
| `evals/full_eval_dataset.json` | The dataset, generated and committed |
| `evals/baseline_scores.json` | The results to compare with, committed |
| `tests/evals/` | The same checks in pytest |

#### Scenarios

| Category | Calls | Example |
| --- | --- | --- |
| `verdict` | `risk_manager._compute_risk` | `verdict_sharp_value_balanced` |
| `appetite` | The same, once per appetite | `appetite_split_balanced_vs_conservative` |
| `bet_slip` | `bet_slip.assess_portfolio` | `bet_slip_single_value_over_exposure` |
| `claim` | `filter_relevant_news`, `compute_timeline`, `classify_claim` | `claim_already_priced_in_after_news` |
| `guardrails` | `guardrails.check_user_claim` | `guardrail_blocks_injection` |
| `routing` | The `route_after_*` functions of `graph.py` | `routing_claim_before_portfolio` |
| `correlation` | `bet_slip.detect_correlations` | `correlation_mutually_exclusive_1x2` |
| `kelly` | `compute_kelly_raw`, `compute_kelly_scaled`, `compute_suggested_stake_pct` | `kelly_balanced_capped_by_exposure` |

The expected values were worked out by hand from the rules. A scenario may only use the expected fields of its category, because a misspelled one would compare nothing and always pass. Numbers may differ by 0.01, fractions of the bankroll by 0.0001.

#### Deterministic flow

```text
full_eval_dataset.json
  -> load and validate
  -> per scenario: pick the check by category -> call the rules -> compare with `expected`
  -> ScenarioResult (passed, detail, actual)
  -> summary (pass rate, per category)
  -> compare with baseline_scores.json
```

An exception inside a scenario counts as a failure of that scenario. Scenarios with `skip: true` do not count.

#### Baseline

The baseline stores whether each scenario passed, and the pass rate. `test_regression.py` fails if a scenario that passed before now fails, or if the pass rate falls by more than `EVAL_REGRESSION_MAX_DROP` (0.05). The second rule catches new scenarios that fail. Without a baseline file the test is skipped. Only `make evals-write-baseline` writes the file, never a test or CI.

#### LLM-judge flow

It needs `RUN_LLM_EVAL=1` for the tests (`make evals-llm`) or `--with-llm` for the report, and a `GROQ_API_KEY` for both. Each scenario runs through the real graph and the real LLMs. The odds, news, probabilities and the user's profile come from the scenario, so neither the MCP server nor a database is needed. If an LLM call fails, the run counts as broken, because the nodes' fallback texts would be graded otherwise.

| Metric | Question | Bar |
| --- | --- | --- |
| `AnswerRelevancyMetric` | Is the report about the question? | `EVAL_LLM_JUDGE_THRESHOLD` (0.7) |
| `FaithfulnessMetric` | Does it contradict the context? | The same |
| `ReasoningQualityMetric` | Does it explain the expected verdict? | The same |
| `ClaimReasoningMetric` | Does the claim check explain its status, with the right numbers? | The same |
| `CalibrationLanguageMetric` | Does it avoid promising an outcome? | 0.5 |

`CalibrationLanguageMetric` gives 0 to phrases that the output guardrail knows, without asking the judge. A judge's answer without a usable score counts as 0.

#### Latency and cost

Latency is the time of the whole graph. Tokens are counted per model, without those of the judge:

```text
cost in USD = (input tokens * input price + output tokens * output price) / 1,000,000
```

| Model | Input | Output |
| --- | --- | --- |
| `openai/gpt-oss-120b` | 0.33 | 0.71 |
| `openai/gpt-oss-20b` | 0.17 | 0.36 |
| Any other | 0.59 | 0.79 |

The first two are [Groq's prices](https://console.groq.com/docs/models) of 2026-12-26 in USD per million tokens. The last row is a higher rate, assumed for Llama 3.3 70B, so that the estimate is rather too high. The prices are constants in `run_evals.py`, so the estimates are wrong once Groq changes them.

#### In CI

The `evals` job runs `tests/evals/` and prints the report, without a database or a key. The LLM tests skip themselves there. Fake LLMs check that the graph reaches the expected verdicts with the scenarios' data.

#### Limitations

- The deterministic scenarios say nothing about the quality of the LLMs' texts.
- The LLM pass needs a key and a network. Its scores vary between runs.
- The baseline covers the deterministic scenarios only, not the judge's scores.
- The thresholds come from the settings, so changed `RISK_*` or `MOVEMENT_*` variables can make scenarios fail.
