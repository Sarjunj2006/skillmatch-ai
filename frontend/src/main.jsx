import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './auth'
import './styles.css'

// The Chrome extension / bookmarklet opens  /#jd=<encoded job text>. Keep it across the login screen.
const m = location.hash.match(/^#jd=([\s\S]*)$/)
if (m) {
  try { sessionStorage.setItem('sm_pending_jd', decodeURIComponent(m[1])) } catch { /* ignore bad encoding */ }
  history.replaceState(null, '', location.pathname)
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <BrowserRouter>
    <AuthProvider>
      <App />
    </AuthProvider>
  </BrowserRouter>
)
