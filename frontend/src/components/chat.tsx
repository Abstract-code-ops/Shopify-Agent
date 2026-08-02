'use client'
import React, { useState, useEffect, useRef } from 'react';
import { Input } from './ui/input';
import ProductCard from './ProductCard';

// ── Types ──────────────────────────────────────────────────────────────

interface Product {
  title: string;
  handle?: string;
  description?: string;
  price?: string;
  compare_at_price?: string;
  inventory_quantity?: number;
  available_for_sale?: boolean;
  sku?: string;
  image_url?: string;
  storefront_url?: string;
  product_type?: string;
  vendor?: string;
  tags?: string[];
  score?: number;
  gid?: string;
  variant_gid?: string;
  product_gid?: string;
  options?: { name: string; values: string[] }[];
  selected_options?: { name: string; value: string }[];
  price_is_stale?: boolean;
  inventory_is_stale?: boolean;
}

interface SSEEvent {
  type: string;
  timestamp: string;
  content?: string;
  role?: string;
  delta?: boolean;
  products?: Product[];
  count?: number;
  tool?: string;
  args?: string;
}

interface ChatMessage {
  role: 'user' | 'assistant' | 'tool_call' | 'tool_return' | 'products';
  content: string;
  products?: Product[];
}

// ── Message Component ──────────────────────────────────────────────────

function Message({
  msg,
  isRTL,
  isAssistantTyping,
}: {
  msg: ChatMessage;
  isRTL: boolean;
  isAssistantTyping: boolean;
}) {
  const isAssistant = msg.role === 'assistant';
  const isUser = msg.role === 'user';
  const isToolCall = msg.role === 'tool_call';
  const isProducts = msg.role === 'products';
  const [displayedContent, setDisplayedContent] = useState('');
  const currentLengthRef = useRef(0);

  // Typing animation for assistant messages
  useEffect(() => {
    if (!isAssistant) {
      setDisplayedContent(msg.content);
      return;
    }
    currentLengthRef.current = 0;
    setDisplayedContent('');

    const intervalId = setInterval(() => {
      if (currentLengthRef.current < msg.content.length) {
        const nextChar = msg.content[currentLengthRef.current];
        setDisplayedContent((prev) => prev + nextChar);
        currentLengthRef.current++;
      } else {
        clearInterval(intervalId);
      }
    }, 5);

    return () => clearInterval(intervalId);
  }, [isAssistant, msg.content]);

  // Utility: format text with basic markdown-style bold
  const formatText = (text: string) => {
    // Bold: **text**
    return text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  };

  if (isProducts && msg.products) {
    return (
      <div className="my-2">
        <div className="text-sm text-gray-400 mb-2">
          Product Results ({msg.products.length})
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {msg.products.map((product, idx) => (
            <ProductCard key={product.variant_gid || product.gid || idx} product={product} />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div
      className={`my-2 p-2 rounded leading-loose ${
        isRTL ? 'text-right' : 'text-left'
      } ${
        isAssistant
          ? 'bg-gray-800 text-white'
          : isToolCall
          ? 'bg-gray-700 text-gray-300 text-sm italic'
          : 'bg-black text-white'
      }`}
    >
      <span className="font-semibold text-xs uppercase tracking-wide">
        {isAssistant
          ? isRTL
            ? 'مساعد'
            : 'Assistant'
          : isToolCall
          ? isRTL
            ? 'أداة'
            : 'Tool'
          : isRTL
          ? 'أنت'
          : 'You'}
        :
      </span>
      {isAssistant && isAssistantTyping && !displayedContent ? (
        <div className="my-2 p-0 rounded bg-transparent text-white inline-block text-right">
          <span className="ml-2 inline-flex items-center space-x-1">
            <span className="w-2 h-2 bg-white rounded-full animate-bounce" style={{ animationDelay: '0ms' }} />
            <span className="w-2 h-2 bg-white rounded-full animate-bounce" style={{ animationDelay: '150ms' }} />
            <span className="w-2 h-2 bg-white rounded-full animate-bounce" style={{ animationDelay: '300ms' }} />
          </span>
        </div>
      ) : isToolCall ? (
        <div className="mt-1 text-xs opacity-75">{msg.content}</div>
      ) : (
        <div
          className="mt-1"
          dangerouslySetInnerHTML={{ __html: formatText(displayedContent) }}
        />
      )}
    </div>
  );
}

// ── Main Chat Component ────────────────────────────────────────────────

export default function Chat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const abortControllerRef = useRef<AbortController | null>(null);
  const [isAssistantTyping, setIsAssistantTyping] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const [shouldAutoScroll, setShouldAutoScroll] = useState(true);
  const [isRTL, setIsRTL] = useState(false);

  // Read backend URL from env var, fall back to localhost.
  // When using the Next.js rewrites proxy (next.config.ts), set this to empty
  // so requests go to the same origin and get proxied to the backend.
  const API_BASE =
    process.env.NEXT_PUBLIC_CHAT_API_URL || '';

  const handleScroll = () => {
    if (!containerRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = containerRef.current;
    const isAtBottom = scrollHeight - scrollTop <= clientHeight + 100;
    setShouldAutoScroll(isAtBottom);
  };

  const scrollToBottom = () => {
    if (containerRef.current && shouldAutoScroll) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  };

  useEffect(() => {
    if (shouldAutoScroll) {
      scrollToBottom();
    }
  }, [messages]);

  async function streamChat(prompt: string) {
    if (!prompt.trim()) return;
    setShouldAutoScroll(true);

    // Add user message
    const userMsg: ChatMessage = { role: 'user', content: prompt };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');

    // Add placeholder assistant message
    const assistantMsg: ChatMessage = { role: 'assistant', content: '' };
    setMessages((prev) => [...prev, assistantMsg]);

    setIsAssistantTyping(true);
    setIsLoading(true);

    // Abort any previous request
    abortControllerRef.current?.abort();
    const abortController = new AbortController();
    abortControllerRef.current = abortController;

    try {
      const response = await fetch(`${API_BASE}/chat/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: prompt }),
        signal: abortController.signal,
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No response body');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // Parse SSE events from the buffer (data: ...\n\n)
        const lines = buffer.split('\n\n');
        buffer = lines.pop() || ''; // keep incomplete chunk in buffer

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const rawData = line.slice(6).trim();
          if (!rawData) continue;

          try {
            const event: SSEEvent = JSON.parse(rawData);

            switch (event.type) {
              case 'text':
                setIsAssistantTyping(false);
                setMessages((prev) => {
                  const newMessages = [...prev];
                  const lastIdx = newMessages.length - 1;
                  if (
                    lastIdx >= 0 &&
                    newMessages[lastIdx].role === 'assistant'
                  ) {
                    newMessages[lastIdx] = {
                      ...newMessages[lastIdx],
                      content: newMessages[lastIdx].content + (event.content || ''),
                    };
                  }
                  return newMessages;
                });
                break;

              case 'tool_call':
                setMessages((prev) => {
                  const toolMsg: ChatMessage = {
                    role: 'tool_call',
                    content: `🔍 Searching products: "${event.args || event.content || ''}"`,
                  };
                  return [...prev, toolMsg];
                });
                break;

              case 'tool_return':
                // Optionally show tool returned status
                break;

              case 'products':
                if (event.products && event.products.length > 0) {
                  const productsMsg: ChatMessage = {
                    role: 'products',
                    content: `${event.count} products found`,
                    products: event.products,
                  };
                  setMessages((prev) => [...prev, productsMsg]);
                }
                break;

              case 'done':
                setIsAssistantTyping(false);
                setIsLoading(false);
                break;

              default:
                break;
            }
          } catch (e) {
            console.warn('Failed to parse SSE event:', e, rawData);
          }
        }
      }
    } catch (error: any) {
      if (error.name === 'AbortError') return;
      console.error('Stream error:', error);
      setMessages((prev) => {
        const newMessages = [...prev];
        const lastIdx = newMessages.length - 1;
        if (lastIdx >= 0 && newMessages[lastIdx].role === 'assistant') {
          newMessages[lastIdx] = {
            ...newMessages[lastIdx],
            content: `⚠️ Error: ${error.message}. Please check that the backend server is running at ${API_BASE}.`,
          };
        }
        return newMessages;
      });
    } finally {
      setIsAssistantTyping(false);
      setIsLoading(false);
    }
  }

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  return (
    <div className="flex justify-center items-center w-full">
      <div className="flex flex-col w-full gap-3">
        {/* Header */}
        <div className="flex justify-between items-center">
          <h2 className="text-lg font-semibold">Shopify Product Search</h2>
          <div className="flex gap-2">
            {isLoading && (
              <span className="text-xs text-green-400 animate-pulse self-center">
                ● Connected
              </span>
            )}
            <button
              onClick={() => {
                setIsRTL((prev) => !prev);
                setMessages([]);
              }}
              className="px-2 py-1 text-sm bg-gray-700 rounded hover:bg-gray-500 hover:cursor-pointer text-white"
            >
              {isRTL ? 'LTR' : 'RTL'}
            </button>
          </div>
        </div>

        {/* Messages container */}
        <div
          ref={containerRef}
          onScroll={handleScroll}
          className="w-full bg-gray-900 p-2 rounded overflow-y-auto max-h-[60vh] min-h-[300px]
            [&::-webkit-scrollbar]:w-2
            [&::-webkit-scrollbar-track]:rounded-full
            [&::-webkit-scrollbar-track]:bg-gray-900
            [&::-webkit-scrollbar-thumb]:rounded-full
            [&::-webkit-scrollbar-thumb]:bg-gray-500
            dark:[&::-webkit-scrollbar-track]:bg-neutral-700
            dark:[&::-webkit-scrollbar-thumb]:bg-neutral-500"
        >
          {messages.length === 0 && (
            <div className="text-gray-500 text-center py-8">
              <p className="text-lg mb-2">🔍 Ask me about products</p>
              <p className="text-sm">
                Try: &ldquo;foam mattress queen size&rdquo; or &ldquo;products from SleepCo&rdquo;
              </p>
            </div>
          )}
          {messages.map((msg, index) => (
            <Message
              key={index}
              msg={msg}
              isRTL={isRTL}
              isAssistantTyping={isAssistantTyping && index === messages.length - 1}
            />
          ))}
        </div>

        {/* Input form */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (input.trim()) streamChat(input);
          }}
          className="relative w-full"
        >
          <Input
            aria-label="Message"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about products..."
            className="w-full pr-12"
            disabled={isLoading}
          />
          <button
            type="submit"
            aria-label="Send message"
            disabled={!input.trim() || isLoading}
            className="absolute right-2 top-1/2 -translate-y-1/2 inline-flex items-center justify-center p-2 rounded-full bg-transparent hover:cursor-pointer disabled:opacity-50"
          >
            <svg
              xmlns="http://www.w3.org/2000/svg"
              className="h-5 w-5 text-gray-400 hover:text-white"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M22 2L11 13" />
              <path d="M22 2l-7 20-4-9-9-4 20-7z" />
            </svg>
          </button>
        </form>
      </div>
    </div>
  );
}
