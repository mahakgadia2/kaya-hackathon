import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import './index.css'
import Chat from './pages/Chat'
import Landing from './pages/Landing'
import Review from './pages/Review'
import Switchgear from './pages/Switchgear'
import Tools from './pages/Tools'

// Home is the product overview; its buttons open the agent chat. /tools is the MCP playground.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter basename="/app">
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/chat" element={<Chat />} />
        <Route path="/review" element={<Review />} />
        <Route path="/switchgear" element={<Switchgear />} />
        <Route path="/about" element={<Navigate to="/" replace />} />
        <Route path="/console" element={<Navigate to="/chat" replace />} />
        <Route path="/tools" element={<Tools />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
