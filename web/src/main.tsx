import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/inter';
import '@fontsource/rajdhani/500.css';
import '@fontsource/rajdhani/600.css';
import '@fontsource/rajdhani/700.css';
import './styles.css';
import App from './App';
import { BrandStage } from './brand/Splash';

const brandStage = /[?&]brand=hero/.test(location.search);
createRoot(document.getElementById('root')!).render(<StrictMode>{brandStage ? <BrandStage freeze={/[?&]freeze=1/.test(location.search)} /> : <App />}</StrictMode>);
