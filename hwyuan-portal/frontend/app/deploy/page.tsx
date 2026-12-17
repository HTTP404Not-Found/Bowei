import { Suspense } from 'react';
import DeployWizard from './DeployWizard';

export default function DeployPage() {
  return (
    <Suspense fallback={<p style={{ padding: 24 }}>載入中...</p>}>
      <DeployWizard />
    </Suspense>
  );
}
