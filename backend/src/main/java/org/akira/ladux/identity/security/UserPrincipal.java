package org.akira.ladux.identity.security;

import java.io.Serial;
import java.io.Serializable;
import java.util.Collection;
import java.util.List;
import org.akira.ladux.identity.entity.User;
import org.jspecify.annotations.Nullable;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

// Wrapper Spring Security cho User — dung trong @AuthenticationPrincipal.
// Map role -> ROLE_ADMIN / ROLE_CUSTOMER / ROLE_STAFF_SALES / ROLE_STAFF_INVENTORY. isEnabled() = user.isActive().
// getTokenVersion() so khop claim JWT de thu hoi access token tuc thi.
// Luu cac truong bat bien va Serializable de cache an toan tren Redis (khong giu JPA entity).
public class UserPrincipal implements UserDetails, Serializable {

    @Serial
    private static final long serialVersionUID = 1L;

    private final Integer id;
    private final String username;
    private final String password;
    private final boolean active;
    private final int tokenVersion;
    private final List<GrantedAuthority> authorities;

    public UserPrincipal(User user) {
        this.id = user.getId();
        this.username = user.getUsername();
        this.password = user.getPassword();
        this.active = user.isActive();
        this.tokenVersion = user.getTokenVersion();
        this.authorities = user.getRoles() == null
                ? List.of()
                : user.getRoles().stream()
                        .<GrantedAuthority>map(role -> new SimpleGrantedAuthority("ROLE_" + role.getName().name()))
                        .toList();
    }

    public Integer getId() {
        return id;
    }

    public int getTokenVersion() {
        return tokenVersion;
    }

    @Override
    public Collection<? extends GrantedAuthority> getAuthorities() {
        return authorities;
    }

    @Override
    public @Nullable String getPassword() {
        return password;
    }

    @Override
    public String getUsername() {
        return username;
    }

    @Override
    public boolean isAccountNonExpired() {
        return true;
    }

    @Override
    public boolean isAccountNonLocked() {
        return active;
    }

    @Override
    public boolean isCredentialsNonExpired() {
        return true;
    }

    @Override
    public boolean isEnabled() {
        return active;
    }
}
