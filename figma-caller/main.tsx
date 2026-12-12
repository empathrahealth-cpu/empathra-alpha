import React from 'react';
import { createRoot } from 'react-dom/client';
import { MobileSchedulingScreen } from './MobileSchedulingScreen';
import './style.css';

const container = document.getElementById('root')!;
createRoot(container).render(<div className="max-w-xl mx-auto">
  <MobileSchedulingScreen requestId={container.dataset.request!} />
</div>);
