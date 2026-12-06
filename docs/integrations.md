# Ecosystem compatibility

| Project | Pinned revision | AgentFlow decision |
| --- | --- | --- |
| ModelServe | `217b0129a08d9e3c02a94ba053e4c7b7ead1155a` | Use the existing Chat Completions adapter. The standalone gateway forwards JSON mode and token usage to its upstream. The local compatibility check puts a real llama.cpp endpoint behind ModelServe and compares the resulting SQL execution with the known paid-order reference. [Pinned source](https://github.com/wjy-Jerry/ModelServe/tree/217b0129a08d9e3c02a94ba053e4c7b7ead1155a) |
| RetrievalForge | `fca363bc355456aa3294b38c59ea8b25ae053414` | The indexed unit is a symbol in a versioned Python code graph. PostgreSQL schema, business terms and foreign keys need a different ingestion contract. AgentFlow uses native catalog queries and explicit term matching. [Pinned source](https://github.com/wjy-Jerry/RetrievalForge/tree/fca363bc355456aa3294b38c59ea8b25ae053414) |
| AgentGuard | `5de7e1376a08f941440c2dc1e76936bc7485fe12` | AgentGuard controls agent tool proposals through a Python SDK. A future tool catalog can delegate tool gating there. SQL scope, tenant identity, durable approval and execution limits belong to this workbench's database boundary. [Pinned source](https://github.com/wjy-Jerry/AgentGuard/tree/5de7e1376a08f941440c2dc1e76936bc7485fe12) |
| PostTrainLab | `1f9be1be697fca05872b5834f0a3f4e541eff040` | Existing adapters serve tool-oriented examples through ModelServe. The commerce split measures SQL and business execution semantics. A meaningful comparison requires a compatible base model, prompt contract and dataset with equivalent labels. [Pinned source](https://github.com/wjy-Jerry/PostTrainLab/tree/1f9be1be697fca05872b5834f0a3f4e541eff040) |
| AgentForge | No revision selected | This product has no general code generation or repository-validation workflow. |

## ModelServe setup

Run the pinned standalone gateway with a model alias that forwards to a JSON-capable inference runtime. Use the model alias for `AF_MODEL_NAME`, its gateway URL ending in `/v1` for `AF_MODEL_URL`, and a workspace API key for `AF_MODEL_KEY` when the gateway requires it. Set `max_output` to at least 800 in the gateway's model registration. The validated setup used CPU Qwen2.5-1.5B-Instruct served by llama.cpp. ModelServe's distributed vLLM profiles have independent requirements and measurements.
