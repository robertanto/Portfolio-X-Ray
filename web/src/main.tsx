import '@fontsource-variable/archivo/wdth.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { DEMO } from './api'
import { App } from './App'
import { Crash } from './Crash'
import './styles.css'

if (DEMO) document.title = 'Portfolio X-Ray demo'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Crash>
      <App />
    </Crash>
  </StrictMode>,
)
