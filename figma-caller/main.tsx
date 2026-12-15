import React from 'react';
import { createRoot } from 'react-dom/client';
import { MobileSchedulingScreen } from './MobileSchedulingScreen';
import { MobileInsuranceScreen } from './MobileInsuranceScreen';
import './style.css';

const container = document.getElementById('root')!;
const coverage = JSON.parse(container.dataset.coverage!);
const practice = coverage.practice || "Willow Creek Therapy";
document.title = practice + " | Patient intake";
createRoot(container).render(<div className="max-w-xl mx-auto">
  {coverage.choose
    ? <MobileInsuranceScreen requestId={container.dataset.request!} options={coverage.options} inactive={coverage.inactive} practice={practice} />
    : <MobileSchedulingScreen requestId={container.dataset.request!} allowed={coverage.allowed} coverageNote={coverage.note} practice={practice} />}
</div>);
