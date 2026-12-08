import React from 'react'
import ReactDOM from 'react-dom/client'
import { RouterProvider } from '@tanstack/react-router'
import { router } from './router.jsx'
import './style.css'
import './index.css'

// GitHub Pages : 404.html stocke le path demandé dans sessionStorage puis
// redirige vers la racine. Ici on restaure cette route pour le SPA.
function restoreSpaRedirect() {
  try {
    const target = sessionStorage.getItem('spa-redirect')
    if (target) {
      sessionStorage.removeItem('spa-redirect')
      router.navigate({ to: target, replace: true })
    }
  } catch {
    // target invalide : on reste sur la route courante
  }
}

restoreSpaRedirect()

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <RouterProvider router={router} />
  </React.StrictMode>,
)
