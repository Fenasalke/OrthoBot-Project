import React, { useState, useRef, useEffect } from 'react'
import axios from 'axios'
import { Stethoscope, User, Send, Loader2 } from 'lucide-react'
import './index.css'

const API_URL = 'http://localhost:8000/ask'
const BACKEND_PING_URL = 'http://localhost:8000/'

// Example questions for welcome screen
const EXAMPLE_QUESTIONS = [
  "What are the key steps in total knee arthroplasty?",
  "How do you manage post-operative complications in hip surgery?",
  "Explain the indications for rotator cuff repair"
]

function App() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [backendOnline, setBackendOnline] = useState(false)
  const [citedSources, setCitedSources] = useState([])
  const [displayedText, setDisplayedText] = useState({})
  const [hoveredBadge, setHoveredBadge] = useState(null)
  const [tooltipPage, setTooltipPage] = useState(null)
  const [tooltipPosition, setTooltipPosition] = useState({ x: 0, y: 0 })
  const tooltipTimeoutRef = useRef(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)

  // Backend status check every 5 seconds
  useEffect(() => {
    const checkBackendStatus = async () => {
      try {
        await axios.get(BACKEND_PING_URL, { timeout: 2000 })
        setBackendOnline(true)
      } catch (err) {
        setBackendOnline(false)
      }
    }

    checkBackendStatus()
    const interval = setInterval(checkBackendStatus, 5000)
    return () => clearInterval(interval)
  }, [])

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages, displayedText])

  // Typing effect for bot messages
  useEffect(() => {
    const intervals = []
    const botMessages = messages.filter(msg => msg.type === 'bot')
    
    botMessages.forEach((msg) => {
      const messageId = msg.id || `bot-${msg.timestamp?.getTime()}`
      const fullText = msg.content || ''
      
      // Only start typing if we haven't displayed this message yet
      if (fullText && displayedText[messageId] === undefined) {
        setDisplayedText(prev => ({ ...prev, [messageId]: '' }))
        let currentIndex = 0
        
        const typeInterval = setInterval(() => {
          currentIndex += 3 // Speed: 3 characters per interval
          if (currentIndex <= fullText.length) {
            setDisplayedText(prev => ({
              ...prev,
              [messageId]: fullText.slice(0, currentIndex)
            }))
          } else {
            setDisplayedText(prev => ({
              ...prev,
              [messageId]: fullText
            }))
            clearInterval(typeInterval)
          }
        }, 15) // 15ms per interval = smooth typing effect
        
        intervals.push(typeInterval)
      }
    })
    
    // Cleanup: clear all intervals when component unmounts or messages change
    return () => {
      intervals.forEach(interval => clearInterval(interval))
    }
  }, [messages])

  // Clean bot message - remove technical prefix text
  const cleanBotMessage = (text) => {
    const cleaned = text.replace(/^Relevant information found from the following context:\s*\n\n/i, '')
    return cleaned.replace(/\[Page \d+\]\s*/g, '')
  }

  const handleExampleQuestion = (question) => {
    setInput(question)
    inputRef.current?.focus()
  }

  const sendMessage = async (messageText = null) => {
    const messageToSend = messageText || input.trim()
    if (!messageToSend || loading) return

    // Input validation: Check if query is too short (less than 3 characters)
    if (messageToSend.trim().length < 3) {
      const errorMessage = {
        type: 'bot',
        content: "Lütfen geçerli bir ortopedik soru sorun.",
        timestamp: new Date(),
        id: `bot-${Date.now()}`
      }
      setMessages(prev => [...prev, errorMessage])
      setInput('')
      return
    }

    setInput('')
    setError(null)
    
    const newUserMessage = {
      type: 'user',
      content: messageToSend,
      timestamp: new Date()
    }
    setMessages(prev => [...prev, newUserMessage])
    setLoading(true)

    try {
      const response = await axios.post(API_URL, {
        question: messageToSend
      }, {
        headers: {
          'Content-Type': 'application/json'
        },
        timeout: 120000  // 120 seconds - increased to prevent premature timeout
      })

      // Extract sources and update sidebar
      const sources = response.data.sources || []
      setCitedSources(sources)

      // Clean the bot message
      const cleanedAnswer = cleanBotMessage(response.data.answer || 'No response received')

      const botMessage = {
        type: 'bot',
        content: cleanedAnswer,
        sources: sources,
        timestamp: new Date(),
        id: `bot-${Date.now()}`
      }
      setMessages(prev => [...prev, botMessage])
    } catch (err) {
      console.error('API Error:', err)
      let errorMessage = 'An error occurred. Please try again.'
      
      // Only set offline if it's a real connection error, not a timeout during processing
      if (err.code === 'ECONNREFUSED' || err.code === 'ERR_NETWORK') {
        setBackendOnline(false)
        errorMessage = 'Connection failed, please check the backend.'
      } else if (err.code === 'ECONNABORTED' || err.message?.includes('timeout')) {
        // Timeout occurred - backend might still be processing
        errorMessage = 'Request took too long. The backend might still be processing your question.'
      }
      
      setError(errorMessage)
      
      const errorMsgObj = {
        type: 'error',
        content: errorMessage,
        timestamp: new Date()
      }
      setMessages(prev => [...prev, errorMsgObj])
    } finally {
      setLoading(false)
      inputRef.current?.focus()
    }
  }

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  // Get unique page numbers from sources
  const getUniquePageNumbers = () => {
    const pages = citedSources
      .map(s => s.page_number)
      .filter(p => p !== null && p !== undefined)
      .sort((a, b) => a - b)
    return [...new Set(pages)]
  }

  // Get content for a specific page number
  const getPageContent = (pageNumber) => {
    const sourceForPage = citedSources.find(s => s.page_number === pageNumber)
    return sourceForPage?.content || null
  }

  // Handle tooltip hover
  const handleBadgeHover = (e, pageNumber) => {
    // Clear any pending timeout
    if (tooltipTimeoutRef.current) {
      clearTimeout(tooltipTimeoutRef.current)
      tooltipTimeoutRef.current = null
    }
    
    const content = getPageContent(pageNumber)
    if (content) {
      const rect = e.currentTarget.getBoundingClientRect()
      setTooltipPage(pageNumber)
      setTooltipPosition({
        x: rect.left + rect.width / 2, // Center of badge
        y: rect.top - 10 // Above the badge
      })
    }
  }

  const handleBadgeLeave = () => {
    // Add delay before closing tooltip
    tooltipTimeoutRef.current = setTimeout(() => {
      setTooltipPage(null)
      tooltipTimeoutRef.current = null
    }, 200) // 200ms delay
  }

  const handleTooltipEnter = () => {
    // Cancel timeout when mouse enters tooltip
    if (tooltipTimeoutRef.current) {
      clearTimeout(tooltipTimeoutRef.current)
      tooltipTimeoutRef.current = null
    }
  }

  const handleTooltipLeave = () => {
    // Close tooltip when mouse leaves tooltip
    setTooltipPage(null)
    if (tooltipTimeoutRef.current) {
      clearTimeout(tooltipTimeoutRef.current)
      tooltipTimeoutRef.current = null
    }
  }

  // Get preview text (first 150-200 chars)
  const getPreviewText = (content) => {
    if (!content) return null
    const preview = content.trim().substring(0, 180)
    return preview.length < content.length ? preview + '...' : preview
  }

  // Get displayed text for a message
  const getDisplayedText = (msg) => {
    if (msg.type === 'bot') {
      const messageId = msg.id || `bot-${msg.timestamp?.getTime()}`
      return displayedText[messageId] !== undefined ? displayedText[messageId] : (msg.content || '')
    }
    return msg.content
  }

  // Check if message is still typing
  const isTyping = (msg) => {
    if (msg.type !== 'bot') return false
    const messageId = msg.id || `bot-${msg.timestamp?.getTime()}`
    const displayed = displayedText[messageId]
    return displayed !== undefined && displayed !== msg.content && displayed.length < (msg.content?.length || 0)
  }

  return (
    <div style={styles.container}>
      {/* Sidebar */}
      <div style={styles.sidebar}>
        <div style={styles.sidebarContent}>
          {/* Logo Section */}
          <div style={styles.logoContainer}>
            <div style={styles.logo}>
              <Stethoscope size={32} color="#3b82f6" />
            </div>
            <h1 style={styles.logoText}>OrthoBot</h1>
            <div style={styles.versionTag}>Campbell's Assistant v1.0</div>
          </div>

          {/* Connection Status */}
          <div style={styles.statusContainer}>
            <div style={styles.statusIndicator}>
              <div
                style={{
                  ...styles.statusLight,
                  backgroundColor: backendOnline ? '#10b981' : '#ef4444',
                  boxShadow: backendOnline 
                    ? '0 0 8px rgba(16, 185, 129, 0.6)' 
                    : '0 0 8px rgba(239, 68, 68, 0.6)'
                }}
              />
            </div>
            <div style={styles.statusTextContainer}>
              <span style={styles.statusText}>
                {backendOnline ? 'System Online' : 'System Offline'}
              </span>
              {loading && (
                <span style={styles.analyzingText}>
                  OrthoBot is analyzing Campbell's... 🧠
                </span>
              )}
            </div>
          </div>

          {/* Cited Sources Box */}
          <div style={styles.sourcesBox}>
            <div style={styles.sourcesBoxTitle}>Cited Sources</div>
            <div style={styles.sourcesBoxContent}>
              {/* Tooltip */}
              {tooltipPage && (
                <div 
                  style={{
                    ...styles.tooltip,
                    left: `${tooltipPosition.x}px`,
                    top: `${tooltipPosition.y}px`,
                    transform: 'translateX(-50%) translateY(-100%)'
                  }}
                  onMouseEnter={handleTooltipEnter}
                  onMouseLeave={handleTooltipLeave}
                >
                  <div style={styles.tooltipArrow} />
                  <div style={styles.tooltipContent} className="tooltip-content-scrollable">
                    {getPageContent(tooltipPage) ? (
                      <div style={styles.tooltipText}>
                        {getPageContent(tooltipPage)}
                      </div>
                    ) : (
                      <div style={styles.tooltipText}>
                        Click to see details
                      </div>
                    )}
                  </div>
                </div>
              )}
              {getUniquePageNumbers().length > 0 ? (
                getUniquePageNumbers().map((page, idx) => {
                  const pageContent = getPageContent(page)
                  return (
                    <div 
                      key={idx} 
                      style={{
                        ...styles.sourcePageBadge,
                        ...(hoveredBadge === idx && styles.sourcePageBadgeHover)
                      }}
                      onMouseEnter={(e) => {
                        setHoveredBadge(idx)
                        handleBadgeHover(e, page)
                      }}
                      onMouseLeave={() => {
                        setHoveredBadge(null)
                        handleBadgeLeave()
                      }}
                    >
                      Page {page}
                    </div>
                  )
                })
              ) : (
                <div style={styles.noSourcesText}>No sources cited yet</div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Main Chat Area */}
      <div style={styles.mainArea}>
        {/* Messages Container */}
        <div style={styles.messagesContainer}>
          {messages.length === 0 && (
            <div style={styles.welcomeContainer}>
              <Stethoscope size={56} color="#3b82f6" style={{ marginBottom: '24px' }} />
              <h2 style={styles.welcomeTitle}>How can I assist your surgery today?</h2>
              <p style={styles.welcomeSubtext}>
                Ask me anything about orthopedic surgery from Campbell's textbook
              </p>
              
              <div style={styles.exampleQuestionsContainer}>
                <div style={styles.exampleQuestionsTitle}>Example questions:</div>
                {EXAMPLE_QUESTIONS.map((question, idx) => (
                  <button
                    key={idx}
                    onClick={() => handleExampleQuestion(question)}
                    style={styles.exampleQuestionButton}
                  >
                    {question}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, index) => {
            const textToDisplay = getDisplayedText(msg)
            const messageIsTyping = isTyping(msg)
            
            return (
              <div
                key={index}
                style={{
                  ...styles.message,
                  ...(msg.type === 'user' ? styles.userMessage : styles.botMessage)
                }}
              >
                <div style={msg.type === 'user' ? {...styles.messageIcon, ...styles.userMessageIcon} : {...styles.messageIcon, ...styles.botMessageIcon}}>
                  {msg.type === 'user' ? (
                    <User size={20} color="#ffffff" />
                  ) : (
                    <Stethoscope size={20} color="#3b82f6" />
                  )}
                </div>
                <div style={styles.messageContent}>
                  <div style={msg.type === 'user' ? {...styles.messageText, ...styles.userMessageText} : {...styles.messageText, ...styles.botMessageText}}>
                    {textToDisplay}
                    {messageIsTyping && <span style={styles.typingCursor}>|</span>}
                  </div>
                </div>
              </div>
            )
          })}

          {loading && (
            <div style={styles.loadingContainer}>
              <Loader2 size={20} color="#3b82f6" style={styles.spinner} />
              <span style={styles.loadingText}>Scanning Campbell's...</span>
            </div>
          )}

          {error && (
            <div style={styles.errorBanner}>
              {error}
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Container */}
        <div style={styles.inputContainer}>
          <div style={styles.inputWrapper}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyPress={handleKeyPress}
              placeholder="Type your question..."
              style={styles.input}
              rows={1}
              disabled={loading}
            />
            <button
              onClick={() => sendMessage()}
              disabled={loading || !input.trim()}
              style={{
                ...styles.sendButton,
                ...((loading || !input.trim()) && styles.sendButtonDisabled)
              }}
            >
              <Send size={20} color="#ffffff" />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

const styles = {
  container: {
    display: 'flex',
    height: '100vh',
    backgroundColor: '#0f172a',
    color: '#ffffff',
    overflow: 'hidden'
  },
  sidebar: {
    width: '300px',
    backgroundColor: '#1e293b',
    borderRight: '1px solid #334155',
    display: 'flex',
    flexDirection: 'column'
  },
  sidebarContent: {
    display: 'flex',
    flexDirection: 'column',
    height: '100%',
    padding: '32px 24px'
  },
  logoContainer: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    textAlign: 'center',
    marginBottom: '32px'
  },
  logo: {
    marginBottom: '16px',
    padding: '16px',
    backgroundColor: '#0f172a',
    borderRadius: '16px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center'
  },
  logoText: {
    fontSize: '28px',
    fontWeight: '700',
    color: '#ffffff',
    marginBottom: '8px',
    letterSpacing: '0.5px'
  },
  versionTag: {
    fontSize: '13px',
    color: '#94a3b8',
    fontWeight: '500'
  },
  statusContainer: {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
    padding: '16px',
    backgroundColor: '#0f172a',
    borderRadius: '12px',
    marginBottom: '24px'
  },
  statusIndicator: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center'
  },
  statusLight: {
    width: '12px',
    height: '12px',
    borderRadius: '50%',
    animation: 'pulse 2s ease-in-out infinite'
  },
  statusTextContainer: {
    display: 'flex',
    flexDirection: 'column',
    gap: '6px',
    flex: 1
  },
  statusText: {
    fontSize: '14px',
    color: '#e2e8f0',
    fontWeight: '500'
  },
  analyzingText: {
    fontSize: '12px',
    color: '#3b82f6',
    fontWeight: '400',
    fontStyle: 'italic',
    animation: 'pulse 2s ease-in-out infinite'
  },
  sourcesBox: {
    marginTop: 'auto',
    backgroundColor: '#0f172a',
    borderRadius: '12px',
    border: '1px solid #334155',
    padding: '20px',
    flexShrink: 0
  },
  sourcesBoxTitle: {
    fontSize: '14px',
    fontWeight: '600',
    color: '#94a3b8',
    marginBottom: '12px',
    textTransform: 'uppercase',
    letterSpacing: '0.5px'
  },
  sourcesBoxContent: {
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    maxHeight: '200px',
    overflowY: 'auto',
    position: 'relative'
  },
  sourcePageBadge: {
    display: 'inline-block',
    padding: '8px 14px',
    backgroundColor: '#1e3a8a',
    color: '#93c5fd',
    borderRadius: '8px',
    fontSize: '12px',
    fontWeight: '500',
    border: '1px solid #3b82f6',
    cursor: 'pointer',
    transition: 'all 0.2s ease',
    boxShadow: '0 2px 4px rgba(59, 130, 246, 0.1)'
  },
  sourcePageBadgeHover: {
    backgroundColor: '#1e40af',
    boxShadow: '0 4px 16px rgba(59, 130, 246, 0.5)',
    transform: 'translateY(-2px)'
  },
  tooltip: {
    position: 'fixed',
    zIndex: 1000,
    pointerEvents: 'auto', // Changed to 'auto' to allow interaction
    width: '300px'
  },
  tooltipArrow: {
    width: 0,
    height: 0,
    borderLeft: '8px solid transparent',
    borderRight: '8px solid transparent',
    borderTop: '8px solid rgba(30, 41, 59, 0.95)',
    marginLeft: 'auto',
    marginRight: 'auto',
    marginBottom: '-1px'
  },
  tooltipContent: {
    backgroundColor: 'rgba(30, 41, 59, 0.95)',
    backdropFilter: 'blur(10px)',
    borderRadius: '12px',
    padding: '14px 16px',
    border: '1px solid rgba(59, 130, 246, 0.3)',
    boxShadow: '0 8px 24px rgba(0, 0, 0, 0.4)',
    maxHeight: '250px',
    overflowY: 'auto',
    overflowX: 'hidden'
  },
  tooltipText: {
    fontSize: '12px',
    color: '#e2e8f0',
    lineHeight: '1.6',
    wordBreak: 'break-word',
    whiteSpace: 'pre-wrap'
  },
  noSourcesText: {
    fontSize: '12px',
    color: '#64748b',
    fontStyle: 'italic'
  },
  mainArea: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    backgroundColor: '#0f172a'
  },
  messagesContainer: {
    flex: 1,
    overflowY: 'auto',
    padding: '32px',
    display: 'flex',
    flexDirection: 'column',
    gap: '24px'
  },
  welcomeContainer: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    height: '100%',
    textAlign: 'center',
    maxWidth: '700px',
    margin: '0 auto'
  },
  welcomeTitle: {
    fontSize: '36px',
    fontWeight: '700',
    marginBottom: '16px',
    color: '#ffffff',
    lineHeight: '1.2'
  },
  welcomeSubtext: {
    fontSize: '18px',
    color: '#94a3b8',
    marginBottom: '40px',
    lineHeight: '1.6'
  },
  exampleQuestionsContainer: {
    display: 'flex',
    flexDirection: 'column',
    gap: '12px',
    width: '100%',
    marginTop: '20px'
  },
  exampleQuestionsTitle: {
    fontSize: '14px',
    color: '#64748b',
    fontWeight: '600',
    textTransform: 'uppercase',
    letterSpacing: '0.5px',
    marginBottom: '8px'
  },
  exampleQuestionButton: {
    padding: '16px 20px',
    backgroundColor: '#1e293b',
    border: '1px solid #334155',
    borderRadius: '12px',
    color: '#e2e8f0',
    fontSize: '15px',
    textAlign: 'left',
    cursor: 'pointer',
    transition: 'all 0.2s ease',
    boxShadow: '0 2px 4px rgba(0, 0, 0, 0.1)',
    fontFamily: 'inherit'
  },
  message: {
    display: 'flex',
    gap: '12px',
    maxWidth: '800px',
    animation: 'fadeIn 0.3s ease-in'
  },
  userMessage: {
    marginLeft: 'auto',
    flexDirection: 'row-reverse'
  },
  botMessage: {
    marginRight: 'auto'
  },
  messageIcon: {
    width: '40px',
    height: '40px',
    borderRadius: '50%',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0
  },
  userMessageIcon: {
    backgroundColor: '#3b82f6',
    boxShadow: '0 4px 12px rgba(59, 130, 246, 0.3)'
  },
  botMessageIcon: {
    backgroundColor: '#1e293b',
    border: '2px solid #3b82f6',
    boxShadow: '0 4px 12px rgba(59, 130, 246, 0.2)'
  },
  messageContent: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    gap: '8px'
  },
  messageText: {
    padding: '18px 22px',
    borderRadius: '20px',
    lineHeight: '1.7',
    fontSize: '15px',
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
    boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)'
  },
  userMessageText: {
    backgroundColor: '#3b82f6',
    color: '#ffffff',
    borderBottomRightRadius: '6px',
    boxShadow: '0 4px 16px rgba(59, 130, 246, 0.4)'
  },
  botMessageText: {
    backgroundColor: '#1e293b',
    color: '#e2e8f0',
    border: '1px solid #334155',
    borderBottomLeftRadius: '6px',
    boxShadow: '0 4px 16px rgba(0, 0, 0, 0.2)'
  },
  typingCursor: {
    display: 'inline-block',
    width: '2px',
    height: '1.2em',
    backgroundColor: '#3b82f6',
    marginLeft: '2px',
    animation: 'blink 1s infinite'
  },
  loadingContainer: {
    display: 'flex',
    alignItems: 'center',
    gap: '12px',
    padding: '16px 20px',
    backgroundColor: '#1e293b',
    borderRadius: '20px',
    border: '1px solid #334155',
    maxWidth: '800px',
    marginRight: 'auto',
    boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)'
  },
  spinner: {
    animation: 'spin 1s linear infinite'
  },
  loadingText: {
    color: '#94a3b8',
    fontSize: '14px'
  },
  errorBanner: {
    backgroundColor: '#7f1d1d',
    color: '#fca5a5',
    padding: '12px 20px',
    borderRadius: '12px',
    border: '1px solid #991b1b',
    marginBottom: '16px',
    textAlign: 'center',
    boxShadow: '0 4px 12px rgba(127, 29, 29, 0.3)'
  },
  inputContainer: {
    padding: '24px 32px',
    backgroundColor: '#0f172a',
    borderTop: '1px solid #334155'
  },
  inputWrapper: {
    display: 'flex',
    gap: '12px',
    maxWidth: '1200px',
    margin: '0 auto',
    alignItems: 'flex-end'
  },
  input: {
    flex: 1,
    backgroundColor: '#1e293b',
    border: '2px solid #334155',
    borderRadius: '20px',
    padding: '16px 20px',
    color: '#ffffff',
    fontSize: '15px',
    fontFamily: 'inherit',
    resize: 'none',
    minHeight: '56px',
    maxHeight: '200px',
    outline: 'none',
    transition: 'border-color 0.2s'
  },
  sendButton: {
    width: '56px',
    height: '56px',
    borderRadius: '20px',
    backgroundColor: '#3b82f6',
    border: 'none',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    cursor: 'pointer',
    transition: 'background-color 0.2s',
    flexShrink: 0,
    boxShadow: '0 4px 12px rgba(59, 130, 246, 0.3)'
  },
  sendButtonDisabled: {
    backgroundColor: '#475569',
    cursor: 'not-allowed',
    opacity: 0.5,
    boxShadow: 'none'
  }
}

// Add keyframes for animations
const styleSheet = document.createElement('style')
styleSheet.textContent = `
  @keyframes fadeIn {
    from {
      opacity: 0;
      transform: translateY(10px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
  
  @keyframes spin {
    from {
      transform: rotate(0deg);
    }
    to {
      transform: rotate(360deg);
    }
  }
  
  @keyframes pulse {
    0%, 100% {
      opacity: 1;
    }
    50% {
      opacity: 0.5;
    }
  }
  
  @keyframes blink {
    0%, 49% {
      opacity: 1;
    }
    50%, 100% {
      opacity: 0;
    }
  }
  
  textarea:focus {
    border-color: #3b82f6 !important;
  }
  
  button:hover:not(:disabled) {
    background-color: #2563eb !important;
  }
  
  button[style*="exampleQuestionButton"]:hover {
    background-color: #334155 !important;
    border-color: #475569 !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2) !important;
    transform: translateY(-1px);
  }
  
  /* Tooltip scrollbar styling */
  .tooltip-content-scrollable::-webkit-scrollbar {
    width: 6px;
  }
  
  .tooltip-content-scrollable::-webkit-scrollbar-track {
    background: rgba(15, 23, 42, 0.5);
    border-radius: 3px;
  }
  
  .tooltip-content-scrollable::-webkit-scrollbar-thumb {
    background: rgba(59, 130, 246, 0.4);
    border-radius: 3px;
  }
  
  .tooltip-content-scrollable::-webkit-scrollbar-thumb:hover {
    background: rgba(59, 130, 246, 0.6);
  }
`
document.head.appendChild(styleSheet)

export default App
