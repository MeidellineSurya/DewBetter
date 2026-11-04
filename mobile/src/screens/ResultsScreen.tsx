import StubScreen from '../components/StubScreen';
import type { RootStackScreenProps } from '../navigation/types';

export default function ResultsScreen({ route }: RootStackScreenProps<'Results'>) {
  return (
    <StubScreen
      title={`Scan ${route.params.scanId}`}
      builtIn="Phase 8"
      description="The cleaned ingredient list and the flags personalized to your skin profile go here. Data comes from the matching engine (Phase 5) and the full scan pipeline (Phase 7)."
    />
  );
}
