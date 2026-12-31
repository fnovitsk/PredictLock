import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/barlow/400.css'
import '@fontsource/barlow/600.css'
import '@fontsource/barlow/700.css'
import '@fontsource/barlow-condensed/600.css'
import { App } from './App'
import { DemoApp } from './demo/DemoApp'
import { IS_DEMO } from './endpoints'
import './index.css'

const root = document.getElementById('root')
if (root === null) {
  throw new Error('index.html has no #root element')
}

createRoot(root).render(<StrictMode>{IS_DEMO ? <DemoApp /> : <App />}</StrictMode>)
