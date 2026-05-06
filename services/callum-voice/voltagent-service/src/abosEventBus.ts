import { EventEmitter } from 'events';

/**
 * Singleton EventBus to facilitate cross-module signaling in the Hub.
 * Used to bridge supervisor decisions to the SSE stream.
 */
class AbosEventBus extends EventEmitter { }

export const abosEventBus = new AbosEventBus();
