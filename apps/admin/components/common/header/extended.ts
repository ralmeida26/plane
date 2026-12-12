/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { TEAMOS_HEADER_SEGMENT_LABELS } from "@/teamos/menu"; // TEAMOS: what the header calls our pages

export const EXTENDED_HEADER_SEGMENT_LABELS: Record<string, string> = { ...TEAMOS_HEADER_SEGMENT_LABELS }; // TEAMOS: our pages
