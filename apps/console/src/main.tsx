import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/manrope";
import "./styles.css";
import { App } from "./app/App";
import { Login } from "./pages/Login";

// /login dùng chung bản dựng này nhưng nằm ngoài /console nên không qua router.
const atLogin = /^\/login\/?$/.test(window.location.pathname);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {atLogin ? <Login /> : <App />}
  </StrictMode>,
);
