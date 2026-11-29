package org.akira.ladux.identity.service.impl;

import lombok.RequiredArgsConstructor;
import org.akira.ladux.identity.repository.RefreshTokenRepository;
import org.akira.ladux.identity.repository.UserRepository;
import org.akira.ladux.identity.service.RefreshTokenSecurityService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class RefreshTokenSecurityServiceImpl implements RefreshTokenSecurityService {
    private final RefreshTokenRepository refreshTokenRepository;
    private final UserRepository userRepository;

    @Autowired(required = false)
    private CacheManager cacheManager;

    @Override
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void handleReuse(String familyId, Integer userId) {
        if (familyId != null && !familyId.isBlank()) {
            refreshTokenRepository.revokeFamily(familyId);
        }
        userRepository.incrementTokenVersion(userId);
        if (cacheManager != null && userId != null) {
            userRepository.findById(userId).ifPresent(user -> {
                Cache cache = cacheManager.getCache("authUsers");
                if (cache != null) {
                    cache.evict(user.getUsername());
                }
            });
        }
    }
}
