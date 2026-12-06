export const ASK_EVENT = "assistant-ask";

/** Open the assistant from anywhere, optionally with a question to ask straight away. */
export const askAssistant = (q?: string) => window.dispatchEvent(new CustomEvent(ASK_EVENT, { detail: { q } }));
