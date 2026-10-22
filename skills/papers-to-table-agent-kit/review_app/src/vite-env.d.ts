/// <reference types="vite/client" />

declare global {
  interface Window {
    __REVIEW_MODE__?: "served" | "offline"
    __OFFLINE_WORKER__?: string
    __REVIEW_PACKAGE__?: import('./api/client').ReviewPackage
  }
}

export {}
