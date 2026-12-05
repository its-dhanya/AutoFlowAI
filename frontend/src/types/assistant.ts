export interface AssistantToolCall {
  name: string;
  input: Record<string, unknown>;
  result: unknown;
  summary: string;
}

export interface AssistantReply {
  answer: string;
  tool_calls: AssistantToolCall[];
  mode: "llm" | "offline";
  model: string | null;
  note?: string;
}

export interface AssistantInfo {
  mode: "llm" | "offline";
  model: string | null;
  tools: string[];
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  calls?: AssistantToolCall[];
  mode?: "llm" | "offline";
  note?: string;
  error?: boolean;
}
