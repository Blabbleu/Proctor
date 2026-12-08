import { createElement as h, useState, useRef, useLayoutEffect, memo } from "react";
import {
  host,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  PALETTE_AREA,
  useValue,
  useQuery,
} from "@hermes/plugin-sdk";
const ID = "proctor-office",
  ROUTE = "/proctor-office",
  CSS = `__FLOOR_CSS__`;
const label = (s) => String(s || "—").replaceAll("_", " "),
  when = (t) =>
    new Date(t * 1000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
const button = (text, fn, props = {}) =>
  h(
    "button",
    { type: "button", className: "po-btn", onClick: fn, ...props },
    text,
  );
const rect = (x, y, width, height, fill, props) =>
  h("rect", { x, y, width, height, fill, ...props });
const stamp = (i) => String(i + 1).padStart(2, "0");
