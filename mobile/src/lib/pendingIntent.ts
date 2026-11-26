// Things to do as soon as a tab shows, left by a screen that is closing.
//
// - Onboarding ends with "Scan my first label": saving the profile swaps onboarding for the tabs
//   (App.tsx), so the button can't open the scan sheet itself. Today opens it instead.
// - Saving a product closes the save sheet and the results on the way back to the Shelf, which
//   then rings the new card and says what it clashes with.
//
// Each note is read once: taking it clears it.

let openScanSheet = false;
let savedProductId: string | null = null;

export function requestScanSheet(): void {
  openScanSheet = true;
}

/** True once, if a scan sheet was requested. */
export function takeScanSheetRequest(): boolean {
  const requested = openScanSheet;
  openScanSheet = false;
  return requested;
}

export function rememberSavedProduct(productId: string): void {
  savedProductId = productId;
}

/** The product just saved from a scan, once. */
export function takeSavedProduct(): string | null {
  const id = savedProductId;
  savedProductId = null;
  return id;
}
