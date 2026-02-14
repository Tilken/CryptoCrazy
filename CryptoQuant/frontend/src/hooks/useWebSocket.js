/**
 * Custom hook para WebSocket connection com suporte a tópicos.
 */

import { useEffect, useRef, useState, useCallback } from 'react';

const WS_BASE_URL = process.env.REACT_APP_WS_URL || 'ws://localhost:8000';

export const useWebSocket = (clientId) => {
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState(null);
  const ws = useRef(null);
  const reconnectTimeout = useRef(null);

  // Subscribers: topic -> callback[]
  const subscribers = useRef(new Map());

  const connect = useCallback(() => {
    try {
      ws.current = new WebSocket(`${WS_BASE_URL}/ws/${clientId}`);

      ws.current.onopen = () => {
        console.log('WebSocket connected');
        setIsConnected(true);

        // Clear reconnect timeout
        if (reconnectTimeout.current) {
          clearTimeout(reconnectTimeout.current);
          reconnectTimeout.current = null;
        }
      };

      ws.current.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          setLastMessage(data);

          // Mensagens de tópico vindas do backend:
          // { topic: 'evolution:taskId', data: {...}, timestamp: '...' }
          if (data.topic && subscribers.current.has(data.topic)) {
            subscribers.current.get(data.topic).forEach((callback) => {
              callback(data.data);
            });
          }
        } catch (e) {
          console.error('Failed to parse WebSocket message:', e);
        }
      };

      ws.current.onerror = (error) => {
        console.error('WebSocket error:', error);
      };

      ws.current.onclose = () => {
        console.log('WebSocket disconnected');
        setIsConnected(false);

        // Reconnect after 3 seconds
        reconnectTimeout.current = setTimeout(() => {
          console.log('Attempting to reconnect...');
          connect();
        }, 3000);
      };
    } catch (error) {
      console.error('Failed to create WebSocket:', error);
    }
  }, [clientId]);

  useEffect(() => {
    connect();

    return () => {
      if (reconnectTimeout.current) {
        clearTimeout(reconnectTimeout.current);
      }
      if (ws.current) {
        ws.current.close();
      }
    };
  }, [connect]);

  const sendMessage = useCallback((message) => {
    if (ws.current && ws.current.readyState === WebSocket.OPEN) {
      ws.current.send(typeof message === 'string' ? message : JSON.stringify(message));
    } else {
      console.warn('WebSocket is not connected');
    }
  }, []);

  const subscribe = useCallback((topic, callback) => {
    if (!subscribers.current.has(topic)) {
      subscribers.current.set(topic, []);
    }
    subscribers.current.get(topic).push(callback);

    // Return unsubscribe function
    return () => {
      const callbacks = subscribers.current.get(topic);
      if (callbacks) {
        const index = callbacks.indexOf(callback);
        if (index > -1) {
          callbacks.splice(index, 1);
        }
      }
    };
  }, []);

  return {
    isConnected,
    lastMessage,
    sendMessage,
    subscribe,
  };
};

