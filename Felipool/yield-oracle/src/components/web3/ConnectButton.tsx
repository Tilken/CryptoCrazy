"use client";

import { ConnectButton as RainbowConnect } from "@rainbow-me/rainbowkit";

export function ConnectButton() {
  return (
    <RainbowConnect
      chainStatus="icon"
      showBalance={false}
      accountStatus={{
        smallScreen: "avatar",
        largeScreen: "full",
      }}
    />
  );
}
