## REACT PATTERNS

### Card Component
```javascript
<div className="card">
  <h2 className="text-xl font-semibold mb-4">Title</h2>
  <div className="space-y-4">
    {/* Content */}
  </div>
</div>
```

### useQuery Pattern
```javascript
const { data, isLoading, error } = useQuery(
  ['key', param1, param2],
  () => api.module.method(param1, param2),
  {
    onSuccess: (data) => {
      // Handle success
    },
  }
);
```

### WebSocket Subscription (hook pattern)
```javascript
useEffect(() => {
  const unsubscribe = subscribe(topic, (data) => {
    // Handle message
  });
  return unsubscribe;
}, [topic, subscribe]);
```

## FASTAPI PATTERNS

### Endpoint com tratamento de erro padrão
```python
@router.post("/endpoint")
async def endpoint_name(request: RequestModel):
    try:
        # Logic here
        return ResponseModel(...)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
```

