import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import './index.css'
import Chat from './pages/Chat'
import Landing from './pages/Landing'
import Tools from './pages/Tools'

// The demo is the chat. /about (product overview) and /tools (MCP playground) are kept but not linked from it.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter basename="/app">
      <Routes>
        <Route path="/" element={<Chat />} />
        <Route path="/about" element={<Landing />} />
        <Route path="/tools" element={<Tools />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
