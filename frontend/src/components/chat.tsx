'use client'
import React, { useState, useEffect, useRef, use } from 'react';
import { Input } from './ui/input';

function Message({msg, isRTL, isAssistantTyping}: { msg: { role: string; content: string }, isRTL: boolean, isAssistantTyping: boolean }) {
    const isAssistant = msg.role === 'assistant';
    const [displayedContent, setDisplayedContent] = useState('');
    const currentLengthRef = useRef(0);

    useEffect(() => {
        if (!isAssistant) {
            // For user messages, just display the content directly.
            setDisplayedContent(msg.content);
            return;
        }
        // For assistant messages, animate the typing effect.
        const intervalId = setInterval(() => {
            // Check if there are new characters to display from the full content prop
            if (currentLengthRef.current < msg.content.length) {
                const nextChar = msg.content[currentLengthRef.current];
                if (!isRTL) {
                    setDisplayedContent(prev => prev + nextChar); // Append for LTR
                } else {
                    // setDisplayedContent(prev => nextChar + prev);
                    setDisplayedContent(prev => prev + nextChar)
                }
                currentLengthRef.current++;
            } else {
                // Once all characters are displayed, we can stop checking.
                // To be fully robust, you could clear the interval here,
                // but letting it run is fine as it does nothing once caught up.
            }
        }, 5); // Typing speed in milliseconds

        return () => clearInterval(intervalId);
        // The effect depends on msg.content. When it changes, the effect can access the new content.
    }, [isAssistant, msg.content]);

    return (<div className={`my-2 p-2 rounded leading-loose ${isRTL ? 'text-right' : 'text-left'} ${isAssistant ? 'bg-gray-800 text-white' : 'bg-black text-white'}`}>
        {isAssistant ? (isRTL ? 'مساعد' : 'Assistant') : (isRTL ? 'أنت' : 'You')}:
        {isAssistantTyping ? 
            <div className="my-2 p-0 rounded leading-loose bg-transparent text-white inline-block text-right">
                <span className="ml-2 inline-flex items-center space-x-1">
                    <span className="w-2 h-2 bg-white rounded-full animate-pulse" />
                    <span className="w-2 h-2 bg-white rounded-full animate-pulse" />
                    <span className="w-2 h-2 bg-white rounded-full animate-pulse" />
                </span>
            </div> : 
            displayedContent
        }
    </div>)

}

export default function Chat() {

    const [messages, setMessages] = useState<{ role: string; content: string}[]>([])
    const [input, setInput] = useState('')
    const esRef = useRef<EventSource | null>(null)

    const containerRef = useRef<HTMLDivElement | null>(null);
    const [isUserScrolling, setIsUserScrolling] = useState(false);
    const [shouldAutoScroll, setShouldAutoScroll] = useState(true);
    const scrollTimeoutRef = useRef<NodeJS.Timeout | null>(null);
    const [isAssistantTyping, setIsAssistantTyping] = useState(false);

    const [isRTL, setIsRTL] = useState(false);

    const handleScroll = () => {
        if (!containerRef.current) return;

        const { scrollTop, scrollHeight, clientHeight } = containerRef.current;
        const isAtBottom = scrollHeight - scrollTop <= clientHeight + 100; // 100px threshold

        if (isAtBottom) {
            setShouldAutoScroll(true);
        } else {
            setShouldAutoScroll(false);
        }
    }

    const scrollToBottom = () => {
        if (containerRef.current && shouldAutoScroll) {
            containerRef.current.scrollTop = containerRef.current.scrollHeight;
        }
    }

    useEffect(() => {
        if (shouldAutoScroll) {
            console.log('Auto-scrolling to bottom');
            scrollToBottom();
        }
    }, [messages]);

    async function streamChat(prompt: string) {
        if (!prompt.trim()) return;
        setShouldAutoScroll(true);

        setMessages(prev => [...prev, { role: 'user', content: prompt }])
        setInput('')
        setMessages(prev => [...prev, { role: 'assistant', content: '' }])

        setIsAssistantTyping(true);

        // Delay before starting the stream to show typing bubble
        // await new Promise(res => setTimeout(res, THINKING_DELAY_MS));
        // setIsAssistantTyping(false);

        const urlBase = 'http://127.0.0.1:8000/'
        const url = `${urlBase}chat/stream_chat?prompt=${encodeURIComponent(prompt)}`

        esRef.current?.close()
        const es = new EventSource(url)
        esRef.current = es
        es.onmessage = (e) => {
            setIsAssistantTyping(false);
            if (e.data === '[DONE]') {
                console.log('Stream complete')
                es.close(); // Cleanly close the connection
                esRef.current = null;
                return
            }

            const response = JSON.parse(e.data)
            const text = response.content;

            // Append the new text chunk to the last assistant message
            setMessages(prev => {
                const newMessages = [...prev];
                const lastMessageIndex = newMessages.length - 1;
                if (lastMessageIndex >= 0 && newMessages[lastMessageIndex].role === 'assistant') {
                    newMessages[lastMessageIndex] = {
                        ...newMessages[lastMessageIndex],
                        content: newMessages[lastMessageIndex].content + text
                    };
                }
                return newMessages;
            });
        }

        es.onerror = (e) => {
            console.error('EventSource failed:', e)
            es.close()
        }
    }

    useEffect(() => {
        return () => {
            esRef.current?.close()
            esRef.current = null
        }
    }, [])

    return (
        <div className="flex justify-center items-center w-full">
            <div className="flex flex-col w-full gap-3">
                <div className="flex justify-between items-center">
                    <h2 className="text-lg font-semibold">Chat</h2>
                    <button
                        onClick={() => {
                            setIsRTL(prev => !prev);
                            // clear messages when toggling
                            setMessages([]);
                        }}
                        className="px-2 py-1 text-sm bg-gray-700 rounded hover:bg-gray-500 hover:cursor-pointer text-white"
                    >
                        {isRTL ? 'Arabic format' : 'Other format'}
                    </button>
                </div>
                <div
                    ref={containerRef}
                    onScroll={handleScroll}
                    className="w-full bg-gray-900 p-2 rounded overflow-y-auto max-h-[60vh]
                        [&::-webkit-scrollbar]:w-2
                        [&::-webkit-scrollbar-track]:rounded-full
                        [&::-webkit-scrollbar-track]:bg-gray-900
                        [&::-webkit-scrollbar-thumb]:rounded-full
                        [&::-webkit-scrollbar-thumb]:bg-gray-500
                        dark:[&::-webkit-scrollbar-track]:bg-neutral-700
                        dark:[&::-webkit-scrollbar-thumb]:bg-neutral-500
                    "
                >
                {messages.map((msg, index) => (
                    <Message key={index} msg={msg} isRTL={isRTL} isAssistantTyping={isAssistantTyping} />
                ))}
                </div>
                <form
                    onSubmit={(e) => {
                        e.preventDefault()
                        if (input.trim()) streamChat(input)
                    }}
                    className="relative w-full"
                >
                    <Input
                        aria-label="Message"
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        placeholder="Type your message..."
                        className="w-full pr-12" /* space for the send button */
                    />

                    <button
                        type="submit"
                        aria-label="Send message"
                        disabled={!input.trim()}
                        className="absolute right-2 top-1/2 -translate-y-1/2 inline-flex items-center justify-center p-2 rounded-full bg-transparent hover:cursor-pointer disabled:opacity-50"
                    >
                        <svg xmlns="http://www.w3.org/2000/svg" className="h-5 w-5 text-gray-400 hover:text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                            <path d="M22 2L11 13" />
                            <path d="M22 2l-7 20-4-9-9-4 20-7z" />
                        </svg>
                    </button>
                </form>
            </div>
        </div>
    )

}