import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { MotionConfig } from "framer-motion";
import App from "./App";
import { DataModeProvider } from "./data/DataModeProvider";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <DataModeProvider>
          <App />
        </DataModeProvider>
      </BrowserRouter>
    </MotionConfig>
  </React.StrictMode>,
);
