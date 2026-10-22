import { sessionFetch } from './api/session'
import React from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './index.css'

async function start() {
  if (window.__REVIEW_MODE__ === 'served') {

    const response = await sessionFetch('/api/package')
    if (!response.ok) throw new Error('Open the session URL printed by the trusted launcher.')
    window.__REVIEW_PACKAGE__ = await response.json()
  }
  createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
}
void start().catch(error => { document.getElementById('root')!.textContent = String(error) })
