-- reserve.lua  KEYS[1]=budget:<team>:<yyyymmdd>
-- ARGV[1]=daily limit  ARGV[2]=tokens to reserve  ARGV[3]=key TTL seconds
-- Returns {1, remaining} on success, {0, remaining} when the budget would be exceeded (429).
local used  = tonumber(redis.call('GET', KEYS[1]) or 0)
local limit = tonumber(ARGV[1])
if used + tonumber(ARGV[2]) > limit then
  return {0, limit - used}
end
used = redis.call('INCRBY', KEYS[1], ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[3])
return {1, limit - used}
