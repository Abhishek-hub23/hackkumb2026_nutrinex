import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./index.css";

const client = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, networkMode: "always" }, mutations: { networkMode: "always" } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><App /></BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);

// Registered by hand so that a browser which refuses service workers (a private window, for
// example) loses offline use and notifications only, without an uncaught error.
if ("serviceWorker" in navigator) {
  const dev = import.meta.env.DEV;
  navigator.serviceWorker
    .register(dev ? "/dev-sw.js?dev-sw" : "/sw.js", { type: dev ? "module" : "classic" })
    .catch(() => undefined);
}
