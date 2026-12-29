import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { initI18n } from './lib/i18n'
import './index.css'

// The language file is loaded first, so the UI never flashes in English.
initI18n().then(() =>
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  )
)
