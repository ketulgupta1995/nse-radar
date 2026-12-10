import { useCallback, useState } from "react";

const KEY = "only-switched-on";

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** "Only switched-on strategies": one remembered choice shared by the Strategies page and Ideas history. */
export function useOnlyOn(): [boolean, (on: boolean) => void] {
  const [onlyOn, set] = useState<boolean>(read);
  const setOnlyOn = useCallback((on: boolean) => {
    try {
      localStorage.setItem(KEY, on ? "1" : "0");
    } catch {
      /* ignore */
    }
    set(on);
  }, []);
  return [onlyOn, setOnlyOn];
}
